using LibraryOps.Domain.Entities;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Application.Contracts;

public sealed record CitationDto(string DocumentId, string Section, DateOnly EffectiveDate, string Reference);

public sealed record FineDto(
    string FineId,
    string LoanId,
    string MemberId,
    decimal Amount,
    decimal OutstandingAmount,
    string Currency,
    DateOnly AssessedOn,
    string Status,
    string ReasonCode);

public sealed record LoanDto(
    string LoanId,
    string MemberId,
    string ItemId,
    DateOnly CheckedOutOn,
    DateOnly DueOn,
    DateOnly? ReturnedOn,
    string Status);

public sealed record MemberSummaryDto(
    string MemberId,
    string DisplayName,
    string MembershipStatus,
    string Standing,
    int ActiveLoanCount,
    int OpenFineCount,
    decimal TotalOutstanding,
    string Currency);

public sealed record LibraryHoursDto(
    DateOnly Date,
    bool IsClosed,
    TimeOnly? OpensAt,
    TimeOnly? ClosesAt,
    string? ClosureReason);

public sealed record WaiverDto(
    string WaiverId,
    string FineId,
    string LoanId,
    string MemberId,
    decimal RequestedAmount,
    string Currency,
    string ReasonCode,
    string Reason,
    IReadOnlyList<CitationDto> Citations,
    string EvidenceJson,
    string Status,
    string ApprovalId,
    string CreatedBy,
    DateTimeOffset CreatedAt,
    string? DecidedBy,
    DateTimeOffset? DecidedAt,
    string? DecisionNote,
    DateTimeOffset? ExecutedAt,
    string? ExecutedBy);

public sealed record ApprovalDto(
    string ApprovalId,
    string WaiverId,
    string Status,
    DateTimeOffset CreatedAt,
    DateTimeOffset ExpiresAt,
    string? DecidedBy,
    DateTimeOffset? DecidedAt,
    string? Comment);

public sealed record ApprovalDetailDto(
    ApprovalDto Approval,
    WaiverDto Waiver,
    FineDto Fine,
    LoanDto Loan);

public sealed record ExecutionResultDto(
    string ExecutionId,
    string WaiverId,
    string ApprovalId,
    string WaiverStatus,
    decimal AmountWaived,
    decimal RemainingOutstanding,
    string FineStatus,
    bool Replayed,
    string ExecutedBy,
    DateTimeOffset ExecutedAt);

public sealed record AuditEventDto(
    long Id,
    string AggregateType,
    string AggregateId,
    string EventType,
    string Actor,
    string CorrelationId,
    DateTimeOffset OccurredAt,
    string PayloadJson);

public sealed record CitationInput(string DocumentId, string Section, DateOnly EffectiveDate);

public sealed record CreateWaiverDraftCommand(
    string FineId,
    decimal RequestedAmount,
    string ReasonCode,
    string Reason,
    IReadOnlyList<CitationInput> Citations,
    string EvidenceJson,
    string Actor,
    string CorrelationId);

public sealed record ApproveWaiverCommand(string WaiverId, string Actor, string? Comment, string CorrelationId);

public sealed record RejectWaiverCommand(string WaiverId, string Actor, string Comment, string CorrelationId);

public sealed record ExecuteWaiverCommand(string WaiverId, string ApprovalId, string IdempotencyKey, string Actor, string CorrelationId);

internal static class ContractMapping
{
    public static CitationDto ToDto(this PolicyCitation citation) =>
        new(citation.DocumentId, citation.Section, citation.EffectiveDate, citation.Reference);

    public static FineDto ToDto(this Fine fine) =>
        new(
            fine.Id.Value,
            fine.LoanId.Value,
            fine.MemberId.Value,
            fine.Amount.Amount,
            fine.OutstandingAmount.Amount,
            Money.CurrencyCode,
            fine.AssessedOn,
            fine.Status.ToString(),
            fine.ReasonCode);

    public static LoanDto ToDto(this Loan loan) =>
        new(
            loan.Id.Value,
            loan.MemberId.Value,
            loan.ItemId.Value,
            loan.CheckedOutOn,
            loan.DueOn,
            loan.ReturnedOn,
            loan.Status.ToString());

    public static WaiverDto ToDto(this WaiverRequest waiver) =>
        new(
            waiver.Id.Value,
            waiver.FineId.Value,
            waiver.LoanId.Value,
            waiver.MemberId.Value,
            waiver.RequestedAmount.Amount,
            Money.CurrencyCode,
            waiver.ReasonCode,
            waiver.Reason,
            waiver.Citations.Select(c => c.ToDto()).ToArray(),
            waiver.EvidenceJson,
            waiver.Status.ToString(),
            waiver.ApprovalId.Value,
            waiver.CreatedBy,
            waiver.CreatedAt,
            waiver.DecidedBy,
            waiver.DecidedAt,
            waiver.DecisionNote,
            waiver.ExecutedAt,
            waiver.ExecutedBy);

    public static ApprovalDto ToDto(this Approval approval, DateTimeOffset now)
    {
        var status = approval.Status == ApprovalStatus.Pending && approval.IsExpired(now)
            ? ApprovalStatus.Expired.ToString()
            : approval.Status.ToString();
        return new ApprovalDto(
            approval.Id.Value,
            approval.WaiverId.Value,
            status,
            approval.CreatedAt,
            approval.ExpiresAt,
            approval.DecidedBy,
            approval.DecidedAt,
            approval.Comment);
    }

    public static AuditEventDto ToDto(this AuditEvent auditEvent) =>
        new(
            auditEvent.Id,
            auditEvent.AggregateType,
            auditEvent.AggregateId,
            auditEvent.EventType,
            auditEvent.Actor,
            auditEvent.CorrelationId,
            auditEvent.OccurredAt,
            auditEvent.PayloadJson);

    public static PolicyCitation ToPolicyCitation(this CitationInput input) =>
        new(input.DocumentId, input.Section, input.EffectiveDate);
}
