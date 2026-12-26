using LibraryOps.Domain.Entities;
using LibraryOps.Infrastructure.Persistence;
using LibraryOps.IntegrationTests.Support;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;

namespace LibraryOps.IntegrationTests;

[Collection(IntegrationCollection.Name)]
public sealed class SchemaAndSeedTests
{
    private readonly IntegrationEnvironment _env;

    public SchemaAndSeedTests(IntegrationEnvironment environment) => _env = environment;

    [Fact]
    public async Task Migrations_apply_and_seed_is_idempotent()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider();
        await using var scope = provider.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();

        Assert.Equal(12, await db.Members.CountAsync());
        Assert.Equal(60, await db.Loans.CountAsync());
        Assert.Equal(25, await db.Fines.CountAsync());
        Assert.Equal(153, await db.LibraryHours.CountAsync());
        Assert.Equal(0, await db.Waivers.CountAsync());
        Assert.Equal(0, await db.AuditEvents.CountAsync());

        var seeder = scope.ServiceProvider.GetRequiredService<DatabaseSeeder>();
        var second = await seeder.SeedAsync();
        Assert.True(second.AlreadySeeded);
        Assert.Equal(12, await db.Members.CountAsync());
        Assert.Equal(25, await db.Fines.CountAsync());
    }

    [Fact]
    public async Task Seed_covers_required_business_cases_with_synthetic_data()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider();
        await using var scope = provider.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();

        var members = await db.Members.AsNoTracking().ToListAsync();
        Assert.All(members, m => Assert.Contains("(synthetic)", m.DisplayName, StringComparison.OrdinalIgnoreCase));
        Assert.Contains(members, m => m.Standing == MemberStanding.Restricted);
        Assert.Contains(members, m => m.MembershipStatus == MembershipStatus.Expired);

        var loans = await db.Loans.AsNoTracking().ToListAsync();
        Assert.InRange(loans.Count, 50, 100);
        var specialLoan = loans.Single(l => l.Id == Domain.ValueObjects.LoanId.From("L-2042"));
        Assert.Equal(new DateOnly(2026, 12, 15), specialLoan.DueOn);
        Assert.Equal(LoanStatus.Returned, specialLoan.Status);

        var fines = await db.Fines.AsNoTracking().ToListAsync();
        var closedDates = await db.LibraryHours.AsNoTracking().Where(h => h.IsClosed).Select(h => h.Date).ToListAsync();
        Assert.Contains(new DateOnly(2026, 12, 15), closedDates);
        Assert.Contains(new DateOnly(2026, 12, 25), closedDates);
        Assert.Contains(new DateOnly(2026, 11, 11), closedDates);

        var closedDayFines = fines.Where(f => closedDates.Contains(f.AssessedOn) && f.ReasonCode == "OVERDUE").Select(f => f.Id.Value).ToArray();
        Assert.Contains("F-1042", closedDayFines);
        Assert.Contains("F-1112", closedDayFines);
        Assert.Contains("F-1113", closedDayFines);

        var f1042 = fines.Single(f => f.Id == Domain.ValueObjects.FineId.From("F-1042"));
        Assert.Equal(12.00m, f1042.Amount.Amount);
        Assert.Equal(FineStatus.Open, f1042.Status);
        Assert.Equal(0, await db.AuditEvents.CountAsync());

        Assert.Contains(fines, f => f.ReasonCode == "LOST_ITEM" && f.Status == FineStatus.Open);
        Assert.Contains(fines, f => f.ReasonCode == "DAMAGE" && f.Status == FineStatus.Open);
        Assert.Contains(fines, f => f.ReasonCode == "EQUIPMENT_REPLACEMENT" && f.Status == FineStatus.Open);
        Assert.Contains(fines, f => f.Status == FineStatus.Paid);
        Assert.Contains(fines, f => f.Status == FineStatus.Waived);
        Assert.Contains(fines, f => f.Status == FineStatus.Void);
        Assert.Contains(fines, f => f.Status == FineStatus.PartiallyPaid && f.OutstandingAmount.Amount > 0 && f.OutstandingAmount.Amount < f.Amount.Amount);
        Assert.Contains(fines, f => f.Amount.Amount == 25.00m);
        Assert.Contains(fines, f => f.Amount.Amount == 25.01m);
        Assert.Contains(fines, f => f.Amount.Amount > 100m);

        var suspended = await db.Members.AsNoTracking().SingleAsync(m => m.Id == Domain.ValueObjects.MemberId.From("M-1011"));
        Assert.Equal(MemberStanding.Restricted, suspended.Standing);
        var restrictedFine = fines.Single(f => f.Id == Domain.ValueObjects.FineId.From("F-1117"));
        Assert.Equal("M-1011", restrictedFine.MemberId.Value);
    }

    [Fact]
    public async Task Database_has_required_constraints_indexes_and_append_only_trigger()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider();
        await using var scope = provider.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();

        var indexRows = await db.Database
            .SqlQueryRaw<IndexRow>("SELECT i.name AS Name, i.is_unique AS IsUnique, i.filter_definition AS FilterDefinition FROM sys.indexes i WHERE i.name IN ('UX_Approvals_WaiverId','UX_Executions_WaiverId','UX_Executions_IdempotencyKey','UX_Waivers_ActiveFine')")
            .ToListAsync();
        Assert.Equal(4, indexRows.Count);
        Assert.All(indexRows, row => Assert.True(row.IsUnique));
        var activeFineIndex = indexRows.Single(row => row.Name == "UX_Waivers_ActiveFine");
        Assert.Contains("PendingApproval", activeFineIndex.FilterDefinition);
        Assert.Contains("Approved", activeFineIndex.FilterDefinition);

        var triggerCount = await db.Database
            .SqlQueryRaw<int>("SELECT COUNT(*) AS Value FROM sys.triggers WHERE name = 'TR_AuditEvents_AppendOnly' AND parent_id = OBJECT_ID('dbo.AuditEvents')")
            .SingleAsync();
        Assert.Equal(1, triggerCount);

        var checkConstraints = await db.Database
            .SqlQueryRaw<string>("SELECT name AS Value FROM sys.check_constraints")
            .ToListAsync();
        foreach (var expected in new[]
        {
            "CK_Fines_Amount_Positive", "CK_Fines_Status_Balance_Consistent",
            "CK_Waivers_Amount_Positive", "CK_Waivers_Status_Valid",
            "CK_Approvals_Status_Valid", "CK_WaiverExecutions_Amount_Positive",
            "CK_AuditEvents_Payload_IsJson", "CK_LibraryHours_Open_Consistent",
        })
        {
            Assert.Contains(expected, checkConstraints);
        }
    }

    private sealed class IndexRow
    {
        public string Name { get; set; } = string.Empty;
        public bool IsUnique { get; set; }
        public string? FilterDefinition { get; set; }
    }
}
