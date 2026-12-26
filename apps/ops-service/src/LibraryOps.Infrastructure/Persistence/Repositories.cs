using LibraryOps.Application.Abstractions;
using LibraryOps.Domain.Entities;
using LibraryOps.Domain.ValueObjects;
using Microsoft.EntityFrameworkCore;

namespace LibraryOps.Infrastructure.Persistence;

internal sealed class FineRepository(LibraryOpsDbContext db) : IFineRepository
{
    public Task<Fine?> GetAsync(FineId id, CancellationToken cancellationToken) =>
        db.Fines.FirstOrDefaultAsync(f => f.Id == id, cancellationToken);
}

internal sealed class LoanRepository(LibraryOpsDbContext db) : ILoanRepository
{
    public Task<Loan?> GetAsync(LoanId id, CancellationToken cancellationToken) =>
        db.Loans.FirstOrDefaultAsync(l => l.Id == id, cancellationToken);
}

internal sealed class MemberRepository(LibraryOpsDbContext db) : IMemberRepository
{
    public Task<Member?> GetAsync(MemberId id, CancellationToken cancellationToken) =>
        db.Members.FirstOrDefaultAsync(m => m.Id == id, cancellationToken);

    public Task<int> CountOpenFinesAsync(MemberId memberId, CancellationToken cancellationToken) =>
        db.Fines.CountAsync(
            f => f.MemberId == memberId && (f.Status == FineStatus.Open || f.Status == FineStatus.PartiallyPaid),
            cancellationToken);

    public async Task<Money> SumOutstandingFinesAsync(MemberId memberId, CancellationToken cancellationToken)
    {
        // Materialize the small set through the Money value converter, then sum in memory.
        var amounts = await db.Fines
            .Where(f => f.MemberId == memberId && (f.Status == FineStatus.Open || f.Status == FineStatus.PartiallyPaid))
            .Select(f => f.OutstandingAmount)
            .ToListAsync(cancellationToken);
        return Money.Create(amounts.Sum(amount => amount.Amount));
    }

    public Task<int> CountActiveLoansAsync(MemberId memberId, CancellationToken cancellationToken) =>
        db.Loans.CountAsync(
            l => l.MemberId == memberId && (l.Status == LoanStatus.Active || l.Status == LoanStatus.Overdue),
            cancellationToken);
}

internal sealed class LibraryHoursRepository(LibraryOpsDbContext db) : ILibraryHoursRepository
{
    public Task<LibraryHours?> GetAsync(DateOnly date, CancellationToken cancellationToken) =>
        db.LibraryHours.FirstOrDefaultAsync(h => h.Date == date, cancellationToken);
}

internal sealed class WaiverRepository(LibraryOpsDbContext db) : IWaiverRepository
{
    public Task<WaiverRequest?> GetAsync(WaiverId id, CancellationToken cancellationToken) =>
        db.Waivers.FirstOrDefaultAsync(w => w.Id == id, cancellationToken);

    public Task<WaiverRequest?> GetActiveForFineAsync(FineId fineId, CancellationToken cancellationToken) =>
        db.Waivers.FirstOrDefaultAsync(
            w => w.FineId == fineId && (w.Status == WaiverStatus.PendingApproval || w.Status == WaiverStatus.Approved),
            cancellationToken);

    public Task AddAsync(WaiverRequest waiver, CancellationToken cancellationToken) =>
        db.Waivers.AddAsync(waiver, cancellationToken).AsTask();
}

internal sealed class ApprovalRepository(LibraryOpsDbContext db) : IApprovalRepository
{
    public Task<Approval?> GetAsync(ApprovalId id, CancellationToken cancellationToken) =>
        db.Approvals.FirstOrDefaultAsync(a => a.Id == id, cancellationToken);

    public async Task<IReadOnlyList<Approval>> ListByStatusAsync(ApprovalStatus status, CancellationToken cancellationToken) =>
        await db.Approvals
            .Where(a => a.Status == status)
            .OrderBy(a => a.CreatedAt)
            .ThenBy(a => a.Id)
            .ToListAsync(cancellationToken);

    public Task AddAsync(Approval approval, CancellationToken cancellationToken) =>
        db.Approvals.AddAsync(approval, cancellationToken).AsTask();
}

internal sealed class WaiverExecutionRepository(LibraryOpsDbContext db) : IWaiverExecutionRepository
{
    public Task<WaiverExecution?> GetByIdempotencyKeyAsync(string idempotencyKey, CancellationToken cancellationToken) =>
        db.WaiverExecutions.FirstOrDefaultAsync(e => e.IdempotencyKey == idempotencyKey, cancellationToken);

    public Task<WaiverExecution?> GetByWaiverAsync(WaiverId waiverId, CancellationToken cancellationToken) =>
        db.WaiverExecutions.FirstOrDefaultAsync(e => e.WaiverId == waiverId, cancellationToken);

    public Task AddAsync(WaiverExecution execution, CancellationToken cancellationToken) =>
        db.WaiverExecutions.AddAsync(execution, cancellationToken).AsTask();
}

internal sealed class AuditEventRepository(LibraryOpsDbContext db) : IAuditEventRepository
{
    public async Task AddRangeAsync(IEnumerable<AuditEvent> events, CancellationToken cancellationToken) =>
        await db.AuditEvents.AddRangeAsync(events, cancellationToken);

    public async Task<IReadOnlyList<AuditEvent>> ListForAggregateAsync(string aggregateType, string aggregateId, CancellationToken cancellationToken) =>
        await db.AuditEvents
            .AsNoTracking()
            .Where(e => e.AggregateType == aggregateType && e.AggregateId == aggregateId)
            .OrderBy(e => e.Id)
            .ToListAsync(cancellationToken);
}

internal sealed class UnitOfWork(LibraryOpsDbContext db) : IUnitOfWork
{
    public Task SaveChangesAsync(CancellationToken cancellationToken) =>
        db.SaveChangesAsync(cancellationToken);

    public Task DiscardChangesAsync(CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        db.ChangeTracker.Clear();
        return Task.CompletedTask;
    }
}
