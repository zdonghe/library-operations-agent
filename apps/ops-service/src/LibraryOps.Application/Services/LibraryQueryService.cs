using LibraryOps.Application.Abstractions;
using LibraryOps.Application.Contracts;
using LibraryOps.Domain.Entities;
using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Application.Services;

/// <summary>Read-side use cases shared by the REST API and the MCP tool surface.</summary>
public sealed class LibraryQueryService
{
    private readonly IFineRepository _fines;
    private readonly ILoanRepository _loans;
    private readonly IMemberRepository _members;
    private readonly ILibraryHoursRepository _hours;
    private readonly IWaiverRepository _waivers;
    private readonly IApprovalRepository _approvals;
    private readonly IWaiverExecutionRepository _executions;
    private readonly IAuditEventRepository _audits;
    private readonly TimeProvider _timeProvider;

    public LibraryQueryService(
        IFineRepository fines,
        ILoanRepository loans,
        IMemberRepository members,
        ILibraryHoursRepository hours,
        IWaiverRepository waivers,
        IApprovalRepository approvals,
        IWaiverExecutionRepository executions,
        IAuditEventRepository audits,
        TimeProvider timeProvider)
    {
        _fines = fines;
        _loans = loans;
        _members = members;
        _hours = hours;
        _waivers = waivers;
        _approvals = approvals;
        _executions = executions;
        _audits = audits;
        _timeProvider = timeProvider;
    }

    public async Task<FineDto> GetFineAsync(string fineId, CancellationToken cancellationToken)
    {
        var id = FineId.From(fineId);
        var fine = await _fines.GetAsync(id, cancellationToken)
            ?? throw new NotFoundException($"Fine {id} was not found.");
        return fine.ToDto();
    }

    public async Task<LoanDto> GetLoanAsync(string loanId, CancellationToken cancellationToken)
    {
        var id = LoanId.From(loanId);
        var loan = await _loans.GetAsync(id, cancellationToken)
            ?? throw new NotFoundException($"Loan {id} was not found.");
        return loan.ToDto();
    }

    public async Task<MemberSummaryDto> GetMemberSummaryAsync(string memberId, CancellationToken cancellationToken)
    {
        var id = MemberId.From(memberId);
        var member = await _members.GetAsync(id, cancellationToken)
            ?? throw new NotFoundException($"Member {id} was not found.");

        var openFines = await _members.CountOpenFinesAsync(id, cancellationToken);
        var outstanding = await _members.SumOutstandingFinesAsync(id, cancellationToken);
        var activeLoans = await _members.CountActiveLoansAsync(id, cancellationToken);

        return new MemberSummaryDto(
            member.Id.Value,
            member.DisplayName,
            member.MembershipStatus.ToString(),
            member.Standing.ToString(),
            activeLoans,
            openFines,
            outstanding.Amount,
            Money.CurrencyCode);
    }

    public async Task<LibraryHoursDto> GetLibraryHoursAsync(DateOnly date, CancellationToken cancellationToken)
    {
        var hours = await _hours.GetAsync(date, cancellationToken)
            ?? throw new NotFoundException($"No library hours are recorded for {date:yyyy-MM-dd}.");

        return new LibraryHoursDto(
            hours.Date,
            hours.IsClosed,
            hours.OpensAt,
            hours.ClosesAt,
            hours.ClosureReason);
    }

    public async Task<WaiverDto> GetWaiverAsync(string waiverId, CancellationToken cancellationToken)
    {
        var id = WaiverId.From(waiverId);
        var waiver = await _waivers.GetAsync(id, cancellationToken)
            ?? throw new NotFoundException($"Waiver {id} was not found.");
        return waiver.ToDto();
    }

    public async Task<ApprovalDetailDto> GetApprovalAsync(string approvalId, CancellationToken cancellationToken)
    {
        var id = ApprovalId.From(approvalId);
        var approval = await _approvals.GetAsync(id, cancellationToken)
            ?? throw new NotFoundException($"Approval {id} was not found.");
        return await BuildApprovalDetailAsync(approval, _timeProvider.GetUtcNow(), cancellationToken);
    }

    public async Task<IReadOnlyList<ApprovalDetailDto>> GetPendingApprovalsAsync(CancellationToken cancellationToken)
    {
        var now = _timeProvider.GetUtcNow();
        var approvals = await _approvals.ListByStatusAsync(ApprovalStatus.Pending, cancellationToken);
        var result = new List<ApprovalDetailDto>();

        foreach (var approval in approvals)
        {
            if (approval.IsExpired(now))
            {
                continue;
            }

            var waiver = await _waivers.GetAsync(approval.WaiverId, cancellationToken);
            if (waiver is null)
            {
                continue;
            }

            var fine = await _fines.GetAsync(waiver.FineId, cancellationToken);
            var loan = await _loans.GetAsync(waiver.LoanId, cancellationToken);
            if (fine is null || loan is null)
            {
                continue;
            }

            result.Add(new ApprovalDetailDto(approval.ToDto(now), waiver.ToDto(), fine.ToDto(), loan.ToDto()));
        }

        return result.OrderBy(item => item.Approval.CreatedAt).ThenBy(item => item.Approval.ApprovalId, StringComparer.Ordinal).ToArray();
    }

    public async Task<IReadOnlyList<AuditEventDto>> GetAuditTrailAsync(string waiverId, CancellationToken cancellationToken)
    {
        var id = WaiverId.From(waiverId);
        var waiver = await _waivers.GetAsync(id, cancellationToken)
            ?? throw new NotFoundException($"Waiver {id} was not found.");

        var events = new List<AuditEvent>();
        events.AddRange(await _audits.ListForAggregateAsync("waiver", waiver.Id.Value, cancellationToken));
        events.AddRange(await _audits.ListForAggregateAsync("approval", waiver.ApprovalId.Value, cancellationToken));

        var execution = await _executions.GetByWaiverAsync(waiver.Id, cancellationToken);
        if (execution is not null)
        {
            events.AddRange(await _audits.ListForAggregateAsync("execution", execution.Id.Value, cancellationToken));
        }

        return events
            .DistinctBy(e => e.Id)
            .OrderBy(e => e.Id)
            .Select(e => e.ToDto())
            .ToArray();
    }

    private async Task<ApprovalDetailDto> BuildApprovalDetailAsync(
        Approval approval,
        DateTimeOffset now,
        CancellationToken cancellationToken)
    {
        var waiver = await _waivers.GetAsync(approval.WaiverId, cancellationToken)
            ?? throw new NotFoundException($"Waiver {approval.WaiverId} for approval {approval.Id} was not found.");
        var fine = await _fines.GetAsync(waiver.FineId, cancellationToken)
            ?? throw new NotFoundException($"Fine {waiver.FineId} for waiver {waiver.Id} was not found.");
        var loan = await _loans.GetAsync(waiver.LoanId, cancellationToken)
            ?? throw new NotFoundException($"Loan {waiver.LoanId} for waiver {waiver.Id} was not found.");

        return new ApprovalDetailDto(approval.ToDto(now), waiver.ToDto(), fine.ToDto(), loan.ToDto());
    }
}
