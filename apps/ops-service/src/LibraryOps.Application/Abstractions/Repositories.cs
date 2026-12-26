using LibraryOps.Domain.Entities;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Application.Abstractions;

public interface IFineRepository
{
    Task<Fine?> GetAsync(FineId id, CancellationToken cancellationToken);
}

public interface ILoanRepository
{
    Task<Loan?> GetAsync(LoanId id, CancellationToken cancellationToken);
}

public interface IMemberRepository
{
    Task<Member?> GetAsync(MemberId id, CancellationToken cancellationToken);
    Task<int> CountOpenFinesAsync(MemberId memberId, CancellationToken cancellationToken);
    Task<Money> SumOutstandingFinesAsync(MemberId memberId, CancellationToken cancellationToken);
    Task<int> CountActiveLoansAsync(MemberId memberId, CancellationToken cancellationToken);
}

public interface ILibraryHoursRepository
{
    Task<LibraryHours?> GetAsync(DateOnly date, CancellationToken cancellationToken);
}

public interface IWaiverRepository
{
    Task<WaiverRequest?> GetAsync(WaiverId id, CancellationToken cancellationToken);

    /// <summary>Returns the single waiver for a fine that is pending or approved, if any.</summary>
    Task<WaiverRequest?> GetActiveForFineAsync(FineId fineId, CancellationToken cancellationToken);
    Task AddAsync(WaiverRequest waiver, CancellationToken cancellationToken);
}

public interface IApprovalRepository
{
    Task<Approval?> GetAsync(ApprovalId id, CancellationToken cancellationToken);
    Task<IReadOnlyList<Approval>> ListByStatusAsync(ApprovalStatus status, CancellationToken cancellationToken);
    Task AddAsync(Approval approval, CancellationToken cancellationToken);
}

public interface IWaiverExecutionRepository
{
    Task<WaiverExecution?> GetByIdempotencyKeyAsync(string idempotencyKey, CancellationToken cancellationToken);
    Task<WaiverExecution?> GetByWaiverAsync(WaiverId waiverId, CancellationToken cancellationToken);
    Task AddAsync(WaiverExecution execution, CancellationToken cancellationToken);
}

public interface IAuditEventRepository
{
    Task AddRangeAsync(IEnumerable<AuditEvent> events, CancellationToken cancellationToken);
    Task<IReadOnlyList<AuditEvent>> ListForAggregateAsync(string aggregateType, string aggregateId, CancellationToken cancellationToken);
}

/// <summary>
/// Persistence boundary for one application use case. A single SaveChangesAsync call is
/// atomic in the EF Core relational provider; optimistic concurrency tokens protect
/// against lost updates on approval decisions and execution.
/// </summary>
public interface IUnitOfWork
{
    Task SaveChangesAsync(CancellationToken cancellationToken);

    /// <summary>Clears pending changes after a concurrency conflict so state can be reloaded.</summary>
    Task DiscardChangesAsync(CancellationToken cancellationToken);
}
