using System.Text.RegularExpressions;
using LibraryOps.Domain.Entities;
using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.ChangeTracking;

namespace LibraryOps.Infrastructure.Persistence;

/// <summary>
/// EF Core SQL Server context for the operations service. Enforces append-only audit
/// writes in the change tracker and translates provider errors into domain exceptions.
/// </summary>
public sealed partial class LibraryOpsDbContext : DbContext
{
    public LibraryOpsDbContext(DbContextOptions<LibraryOpsDbContext> options) : base(options)
    {
    }

    public DbSet<Fine> Fines => Set<Fine>();
    public DbSet<Loan> Loans => Set<Loan>();
    public DbSet<Member> Members => Set<Member>();
    public DbSet<LibraryHours> LibraryHours => Set<LibraryHours>();
    public DbSet<WaiverRequest> Waivers => Set<WaiverRequest>();
    public DbSet<Approval> Approvals => Set<Approval>();
    public DbSet<WaiverExecution> WaiverExecutions => Set<WaiverExecution>();
    public DbSet<AuditEvent> AuditEvents => Set<AuditEvent>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        ArgumentNullException.ThrowIfNull(modelBuilder);
        EntityConfigurations.Configure(modelBuilder);
    }

    public override int SaveChanges(bool acceptAllChangesOnSuccess)
    {
        GuardAuditEventsAreAppendOnly();
        try
        {
            return base.SaveChanges(acceptAllChangesOnSuccess);
        }
        catch (DbUpdateConcurrencyException ex)
        {
            throw new ConcurrencyConflictException("The record changed concurrently. Reload and retry.", ex);
        }
        catch (DbUpdateException ex) when (TryGetSqlError(ex, out var number, out var constraint) && (number is 2601 or 2627))
        {
            throw new DuplicateKeyException($"A unique database constraint was violated ({constraint ?? "unknown"}).", constraint, ex);
        }
    }

    public override Task<int> SaveChangesAsync(bool acceptAllChangesOnSuccess, CancellationToken cancellationToken = default)
    {
        GuardAuditEventsAreAppendOnly();
        return SaveCoreAsync(acceptAllChangesOnSuccess, cancellationToken);
    }

    private async Task<int> SaveCoreAsync(bool acceptAllChangesOnSuccess, CancellationToken cancellationToken)
    {
        try
        {
            return await base.SaveChangesAsync(acceptAllChangesOnSuccess, cancellationToken).ConfigureAwait(false);
        }
        catch (DbUpdateConcurrencyException ex)
        {
            throw new ConcurrencyConflictException("The record changed concurrently. Reload and retry.", ex);
        }
        catch (DbUpdateException ex) when (TryGetSqlError(ex, out var number, out var constraint) && (number is 2601 or 2627))
        {
            throw new DuplicateKeyException($"A unique database constraint was violated ({constraint ?? "unknown"}).", constraint, ex);
        }
    }

    private void GuardAuditEventsAreAppendOnly()
    {
        foreach (var entry in ChangeTracker.Entries<AuditEvent>())
        {
            if (entry.State is EntityState.Modified or EntityState.Deleted)
            {
                throw new InvalidOperationException("Audit events are append-only and cannot be modified or deleted.");
            }
        }
    }

    private static bool TryGetSqlError(DbUpdateException exception, out int number, out string? constraint)
    {
        number = 0;
        constraint = null;
        if (exception.InnerException is not SqlException sqlException)
        {
            return false;
        }

        number = sqlException.Number;
        var match = UniqueConstraintPattern().Match(sqlException.Message);
        if (match.Success)
        {
            constraint = match.Groups[1].Value;
        }

        return true;
    }

    [GeneratedRegex("(?:unique index|UNIQUE KEY constraint|INDEX constraint) '([^']+)'", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)]
    private static partial Regex UniqueConstraintPattern();
}

internal static class EntityConfigurations
{
    public static void Configure(ModelBuilder builder)
    {
        ConfigureFine(builder);
        ConfigureLoan(builder);
        ConfigureMember(builder);
        ConfigureLibraryHours(builder);
        ConfigureWaiver(builder);
        ConfigureApproval(builder);
        ConfigureExecution(builder);
        ConfigureAudit(builder);
    }

    private static void ConfigureFine(ModelBuilder builder)
    {
        builder.Entity<Fine>(entity =>
        {
            entity.ToTable("Fines", table =>
            {
                table.HasCheckConstraint("CK_Fines_Amount_Positive", "[Amount] > 0");
                table.HasCheckConstraint("CK_Fines_Outstanding_Within_Amount", "[OutstandingAmount] >= 0 AND [OutstandingAmount] <= [Amount]");
                table.HasCheckConstraint("CK_Fines_Status_Valid", "[Status] IN ('Open','PartiallyPaid','Paid','Waived','Void')");
                table.HasCheckConstraint(
                    "CK_Fines_Status_Balance_Consistent",
                    "([Status] IN ('Paid','Waived','Void') AND [OutstandingAmount] = 0) OR ([Status] = 'Open' AND [OutstandingAmount] = [Amount]) OR ([Status] = 'PartiallyPaid' AND [OutstandingAmount] > 0 AND [OutstandingAmount] < [Amount])");
            });
            entity.HasKey(f => f.Id);
            entity.Property(f => f.Id).HasConversion(v => v.Value, v => FineId.From(v)).HasMaxLength(32);
            entity.Property(f => f.LoanId).HasConversion(v => v.Value, v => LoanId.From(v)).HasMaxLength(32);
            entity.Property(f => f.MemberId).HasConversion(v => v.Value, v => MemberId.From(v)).HasMaxLength(32);
            entity.Property(f => f.Amount).HasConversion(v => v.Amount, v => Money.Create(v)).HasColumnType("decimal(12,2)");
            entity.Property(f => f.OutstandingAmount).HasConversion(v => v.Amount, v => Money.Create(v)).HasColumnType("decimal(12,2)");
            entity.Property(f => f.AssessedOn).HasColumnType("date");
            entity.Property(f => f.Status).HasConversion<string>().HasMaxLength(24);
            entity.Property(f => f.ReasonCode).HasMaxLength(40).IsRequired();
            entity.Property(f => f.RowVersion).IsRowVersion();
            entity.HasIndex(f => f.MemberId).HasDatabaseName("IX_Fines_MemberId");
            entity.HasIndex(f => f.LoanId).HasDatabaseName("IX_Fines_LoanId");
            entity.HasOne<Loan>().WithMany().HasForeignKey(f => f.LoanId).OnDelete(DeleteBehavior.Restrict);
            entity.HasOne<Member>().WithMany().HasForeignKey(f => f.MemberId).OnDelete(DeleteBehavior.Restrict);
        });
    }

    private static void ConfigureLoan(ModelBuilder builder)
    {
        builder.Entity<Loan>(entity =>
        {
            entity.ToTable("Loans", table =>
            {
                table.HasCheckConstraint("CK_Loans_Due_After_Checkout", "[DueOn] >= [CheckedOutOn]");
                table.HasCheckConstraint("CK_Loans_Returned_After_Checkout", "[ReturnedOn] IS NULL OR [ReturnedOn] >= [CheckedOutOn]");
                table.HasCheckConstraint("CK_Loans_Status_Valid", "[Status] IN ('Active','Returned','Overdue')");
                table.HasCheckConstraint(
                    "CK_Loans_Status_Returned_Consistent",
                    "([Status] = 'Returned' AND [ReturnedOn] IS NOT NULL) OR ([Status] IN ('Active','Overdue') AND [ReturnedOn] IS NULL)");
            });
            entity.HasKey(l => l.Id);
            entity.Property(l => l.Id).HasConversion(v => v.Value, v => LoanId.From(v)).HasMaxLength(32);
            entity.Property(l => l.MemberId).HasConversion(v => v.Value, v => MemberId.From(v)).HasMaxLength(32);
            entity.Property(l => l.ItemId).HasConversion(v => v.Value, v => ItemId.From(v)).HasMaxLength(32);
            entity.Property(l => l.CheckedOutOn).HasColumnType("date");
            entity.Property(l => l.DueOn).HasColumnType("date");
            entity.Property(l => l.ReturnedOn).HasColumnType("date");
            entity.Property(l => l.Status).HasConversion<string>().HasMaxLength(24);
            entity.HasIndex(l => l.MemberId).HasDatabaseName("IX_Loans_MemberId");
            entity.HasOne<Member>().WithMany().HasForeignKey(l => l.MemberId).OnDelete(DeleteBehavior.Restrict);
        });
    }

    private static void ConfigureMember(ModelBuilder builder)
    {
        builder.Entity<Member>(entity =>
        {
            entity.ToTable("Members", table =>
            {
                table.HasCheckConstraint("CK_Members_MembershipStatus_Valid", "[MembershipStatus] IN ('Active','Suspended','Expired')");
                table.HasCheckConstraint("CK_Members_Standing_Valid", "[Standing] IN ('Good','Restricted')");
            });
            entity.HasKey(m => m.Id);
            entity.Property(m => m.Id).HasConversion(v => v.Value, v => MemberId.From(v)).HasMaxLength(32);
            entity.Property(m => m.DisplayName).HasMaxLength(120).IsRequired();
            entity.Property(m => m.MembershipStatus).HasConversion<string>().HasMaxLength(24);
            entity.Property(m => m.Standing).HasConversion<string>().HasMaxLength(24);
        });
    }

    private static void ConfigureLibraryHours(ModelBuilder builder)
    {
        builder.Entity<LibraryHours>(entity =>
        {
            entity.ToTable("LibraryHours", table =>
            {
                table.HasCheckConstraint("CK_LibraryHours_Open_Consistent", "([IsClosed] = 1 AND [OpensAt] IS NULL AND [ClosesAt] IS NULL AND [ClosureReason] IS NOT NULL) OR ([IsClosed] = 0 AND [OpensAt] IS NOT NULL AND [ClosesAt] IS NOT NULL AND [OpensAt] < [ClosesAt] AND [ClosureReason] IS NULL)");
            });
            entity.HasKey(h => h.Date);
            entity.Property(h => h.Date).HasColumnType("date");
            entity.Property(h => h.OpensAt).HasColumnType("time(0)");
            entity.Property(h => h.ClosesAt).HasColumnType("time(0)");
            entity.Property(h => h.ClosureReason).HasMaxLength(200);
        });
    }

    private static void ConfigureWaiver(ModelBuilder builder)
    {
        builder.Entity<WaiverRequest>(entity =>
        {
            entity.ToTable("Waivers", table =>
            {
                table.HasCheckConstraint("CK_Waivers_Amount_Positive", "[RequestedAmount] > 0");
                table.HasCheckConstraint("CK_Waivers_Status_Valid", "[Status] IN ('PendingApproval','Approved','Rejected','Executed','Expired')");
                table.HasCheckConstraint(
                    "CK_Waivers_Decision_Consistent",
                    "([Status] = 'PendingApproval' AND [DecidedAt] IS NULL) OR ([Status] = 'Executed' AND [ExecutedAt] IS NOT NULL) OR ([Status] IN ('Approved','Rejected','Expired') AND [DecidedAt] IS NOT NULL)");
            });
            entity.HasKey(w => w.Id);
            entity.Property(w => w.Id).HasConversion(v => v.Value, v => WaiverId.From(v)).HasMaxLength(32);
            entity.Property(w => w.FineId).HasConversion(v => v.Value, v => FineId.From(v)).HasMaxLength(32);
            entity.Property(w => w.LoanId).HasConversion(v => v.Value, v => LoanId.From(v)).HasMaxLength(32);
            entity.Property(w => w.MemberId).HasConversion(v => v.Value, v => MemberId.From(v)).HasMaxLength(32);
            entity.Property(w => w.RequestedAmount).HasConversion(v => v.Amount, v => Money.Create(v)).HasColumnType("decimal(12,2)");
            entity.Property(w => w.ReasonCode).HasMaxLength(40).IsRequired();
            entity.Property(w => w.Reason).HasMaxLength(1000).IsRequired();
            entity.Property(w => w.EvidenceJson).HasMaxLength(20_000).IsRequired();
            entity.Property(w => w.Status).HasConversion<string>().HasMaxLength(24);
            entity.Property(w => w.ApprovalId).HasConversion(v => v.Value, v => ApprovalId.From(v)).HasMaxLength(32);
            entity.Property(w => w.CreatedBy).HasMaxLength(100).IsRequired();
            entity.Property(w => w.DecidedBy).HasMaxLength(100);
            entity.Property(w => w.DecisionNote).HasMaxLength(500);
            entity.Property(w => w.ExecutedBy).HasMaxLength(100);
            entity.Property(w => w.ExecutionIdempotencyKey).HasMaxLength(128);
            entity.Property(w => w.RowVersion).IsRowVersion();

            entity.OwnsMany(w => w.Citations, citations =>
            {
                citations.ToTable("WaiverCitations");
                citations.WithOwner().HasForeignKey("WaiverId");
                citations.Property<int>("Ordinal");
                citations.HasKey("WaiverId", "Ordinal");
                citations.Property(c => c.DocumentId).HasMaxLength(64).IsRequired();
                citations.Property(c => c.Section).HasMaxLength(32).IsRequired();
                citations.Property(c => c.EffectiveDate).HasColumnType("date");
                citations.Ignore(c => c.Reference);
            });
            entity.Navigation(w => w.Citations).UsePropertyAccessMode(PropertyAccessMode.Field);
            entity.HasIndex(w => w.FineId).HasDatabaseName("IX_Waivers_FineId");
            entity.HasIndex(w => w.ApprovalId).HasDatabaseName("IX_Waivers_ApprovalId");
            entity.HasIndex(w => w.FineId)
                .HasDatabaseName("UX_Waivers_ActiveFine")
                .IsUnique()
                .HasFilter("[Status] IN ('PendingApproval', 'Approved')");
            entity.HasOne<Fine>().WithMany().HasForeignKey(w => w.FineId).OnDelete(DeleteBehavior.Restrict);
            entity.HasOne<Loan>().WithMany().HasForeignKey(w => w.LoanId).OnDelete(DeleteBehavior.Restrict);
            entity.HasOne<Member>().WithMany().HasForeignKey(w => w.MemberId).OnDelete(DeleteBehavior.Restrict);
        });
    }

    private static void ConfigureApproval(ModelBuilder builder)
    {
        builder.Entity<Approval>(entity =>
        {
            entity.ToTable("Approvals", table =>
            {
                table.HasCheckConstraint("CK_Approvals_Status_Valid", "[Status] IN ('Pending','Approved','Rejected','Expired')");
                table.HasCheckConstraint("CK_Approvals_Expiry_After_Creation", "[ExpiresAt] > [CreatedAt]");
                table.HasCheckConstraint(
                    "CK_Approvals_Decision_Consistent",
                    "([Status] = 'Pending' AND [DecidedAt] IS NULL) OR ([Status] = 'Expired') OR ([Status] IN ('Approved','Rejected') AND [DecidedAt] IS NOT NULL AND [DecidedBy] IS NOT NULL)");
            });
            entity.HasKey(a => a.Id);
            entity.Property(a => a.Id).HasConversion(v => v.Value, v => ApprovalId.From(v)).HasMaxLength(32);
            entity.Property(a => a.WaiverId).HasConversion(v => v.Value, v => WaiverId.From(v)).HasMaxLength(32);
            entity.Property(a => a.Status).HasConversion<string>().HasMaxLength(24);
            entity.Property(a => a.DecidedBy).HasMaxLength(100);
            entity.Property(a => a.Comment).HasMaxLength(500);
            entity.Property(a => a.RowVersion).IsRowVersion();
            entity.HasIndex(a => a.WaiverId).HasDatabaseName("UX_Approvals_WaiverId").IsUnique();
            entity.HasIndex(a => a.Status).HasDatabaseName("IX_Approvals_Status");
            entity.HasOne<WaiverRequest>().WithMany().HasForeignKey(a => a.WaiverId).OnDelete(DeleteBehavior.Restrict);
        });
    }

    private static void ConfigureExecution(ModelBuilder builder)
    {
        builder.Entity<WaiverExecution>(entity =>
        {
            entity.ToTable("WaiverExecutions", table =>
            {
                table.HasCheckConstraint("CK_WaiverExecutions_Amount_Positive", "[Amount] > 0");
            });
            entity.HasKey(e => e.Id);
            entity.Property(e => e.Id).HasConversion(v => v.Value, v => ExecutionId.From(v)).HasMaxLength(32);
            entity.Property(e => e.WaiverId).HasConversion(v => v.Value, v => WaiverId.From(v)).HasMaxLength(32);
            entity.Property(e => e.ApprovalId).HasConversion(v => v.Value, v => ApprovalId.From(v)).HasMaxLength(32);
            entity.Property(e => e.FineId).HasConversion(v => v.Value, v => FineId.From(v)).HasMaxLength(32);
            entity.Property(e => e.IdempotencyKey).HasMaxLength(128).IsRequired();
            entity.Property(e => e.Amount).HasConversion(v => v.Amount, v => Money.Create(v)).HasColumnType("decimal(12,2)");
            entity.Property(e => e.ExecutedBy).HasMaxLength(100).IsRequired();
            entity.HasIndex(e => e.WaiverId).HasDatabaseName("UX_Executions_WaiverId").IsUnique();
            entity.HasIndex(e => e.IdempotencyKey).HasDatabaseName("UX_Executions_IdempotencyKey").IsUnique();
            entity.HasOne<WaiverRequest>().WithMany().HasForeignKey(e => e.WaiverId).OnDelete(DeleteBehavior.Restrict);
            entity.HasOne<Approval>().WithMany().HasForeignKey(e => e.ApprovalId).OnDelete(DeleteBehavior.Restrict);
            entity.HasOne<Fine>().WithMany().HasForeignKey(e => e.FineId).OnDelete(DeleteBehavior.Restrict);
        });
    }

    private static void ConfigureAudit(ModelBuilder builder)
    {
        builder.Entity<AuditEvent>(entity =>
        {
            entity.ToTable("AuditEvents", table =>
            {
                table.HasCheckConstraint("CK_AuditEvents_Payload_IsJson", "ISJSON([PayloadJson]) = 1");
            });
            entity.HasKey(a => a.Id);
            entity.Property(a => a.Id).UseIdentityColumn();
            entity.Property(a => a.AggregateType).HasMaxLength(40).IsRequired();
            entity.Property(a => a.AggregateId).HasMaxLength(64).IsRequired();
            entity.Property(a => a.EventType).HasMaxLength(80).IsRequired();
            entity.Property(a => a.Actor).HasMaxLength(100).IsRequired();
            entity.Property(a => a.CorrelationId).HasMaxLength(100).IsRequired();
            entity.Property(a => a.PayloadJson).HasMaxLength(4_000).IsRequired();
            entity.HasIndex(a => new { a.AggregateType, a.AggregateId, a.Id }).HasDatabaseName("IX_AuditEvents_Aggregate");
        });
    }
}
