using System.Text.Json;
using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Domain.Entities;

public enum WaiverStatus
{
    PendingApproval,
    Approved,
    Rejected,
    Executed,
    Expired,
}

/// <summary>
/// A request to waive all or part of a fine. This is the workflow's central aggregate.
/// Creating a waiver never changes the fine; only an execution after an approved,
/// unexpired approval and a successful <see cref="MarkExecuted"/> authorises the
/// application layer to reduce the fine balance.
/// </summary>
public sealed class WaiverRequest
{
    public WaiverId Id { get; private set; }
    public FineId FineId { get; private set; }
    public LoanId LoanId { get; private set; }
    public MemberId MemberId { get; private set; }
    public Money RequestedAmount { get; private set; }
    public string ReasonCode { get; private set; }
    public string Reason { get; private set; }
    public IReadOnlyList<PolicyCitation> Citations { get; private set; }
    public string EvidenceJson { get; private set; }
    public WaiverStatus Status { get; private set; }
    public ApprovalId ApprovalId { get; private set; }
    public string CreatedBy { get; private set; }
    public DateTimeOffset CreatedAt { get; private set; }
    public string? DecidedBy { get; private set; }
    public DateTimeOffset? DecidedAt { get; private set; }
    public string? DecisionNote { get; private set; }
    public DateTimeOffset? ExecutedAt { get; private set; }
    public string? ExecutedBy { get; private set; }
    public string? ExecutionIdempotencyKey { get; private set; }
    public byte[] RowVersion { get; private set; } = [];

    private WaiverRequest()
    {
        RequestedAmount = Money.Zero;
        ReasonCode = string.Empty;
        Reason = string.Empty;
        Citations = new List<PolicyCitation>();
        EvidenceJson = "{}";
        CreatedBy = string.Empty;
    }

    public static WaiverRequest Create(
        WaiverId id,
        FineId fineId,
        LoanId loanId,
        MemberId memberId,
        Money requestedAmount,
        string reasonCode,
        string reason,
        IReadOnlyList<PolicyCitation> citations,
        string evidenceJson,
        string createdBy,
        DateTimeOffset createdAt,
        ApprovalId approvalId)
    {
        if (requestedAmount.Amount <= 0m)
        {
            throw new DomainValidationException("Requested waiver amount must be positive.");
        }

        if (string.IsNullOrWhiteSpace(reasonCode))
        {
            throw new DomainValidationException("Waiver reason code is required.");
        }

        var normalizedReasonCode = reasonCode.Trim();
        if (normalizedReasonCode.Length > 40 || !IsUpperSnakeCase(normalizedReasonCode))
        {
            throw new DomainValidationException("Waiver reason code must be uppercase letters, digits, and underscores, up to 40 characters.");
        }

        if (string.IsNullOrWhiteSpace(reason))
        {
            throw new DomainValidationException("Waiver reason is required.");
        }

        var normalizedReason = reason.Trim();
        if (normalizedReason.Length > 1000)
        {
            throw new DomainValidationException("Waiver reason cannot exceed 1000 characters.");
        }

        var citationList = citations?.ToArray() ?? [];
        if (citationList.Length == 0)
        {
            throw new DomainValidationException("A waiver draft requires at least one policy citation.");
        }

        if (citationList.Length > 10)
        {
            throw new DomainValidationException("A waiver draft cannot include more than 10 policy citations.");
        }

        if (citationList.Any(c => c is null))
        {
            throw new DomainValidationException("Policy citations cannot contain null entries.");
        }

        var normalizedEvidence = RequireJsonObject(evidenceJson, "Waiver evidence must be a JSON object.", maxLength: 20_000);
        var normalizedCreatedBy = NormalizeActor(createdBy);

        return new WaiverRequest
        {
            Id = id,
            FineId = fineId,
            LoanId = loanId,
            MemberId = memberId,
            RequestedAmount = requestedAmount,
            ReasonCode = normalizedReasonCode,
            Reason = normalizedReason,
            Citations = citationList.ToList(),
            EvidenceJson = normalizedEvidence,
            Status = WaiverStatus.PendingApproval,
            ApprovalId = approvalId,
            CreatedBy = normalizedCreatedBy,
            CreatedAt = createdAt,
        };
    }

    /// <summary>Records a supervisor approval. Only a pending request can be approved.</summary>
    public void Approve(ApprovalId approvalId, string actor, string? comment, DateTimeOffset at)
    {
        EnsurePendingApproval();
        EnsureMatchingApproval(approvalId);

        var normalizedActor = NormalizeActor(actor);
        var normalizedComment = NormalizeOptionalComment(comment);

        Status = WaiverStatus.Approved;
        DecidedBy = normalizedActor;
        DecidedAt = at;
        DecisionNote = normalizedComment;
    }

    /// <summary>Records a supervisor rejection. Rejection is terminal; a comment is mandatory.</summary>
    public void Reject(ApprovalId approvalId, string actor, string comment, DateTimeOffset at)
    {
        EnsurePendingApproval();
        EnsureMatchingApproval(approvalId);

        if (string.IsNullOrWhiteSpace(comment))
        {
            throw new DomainValidationException("A rejection comment is required.");
        }

        var normalizedActor = NormalizeActor(actor);
        var normalizedComment = NormalizeOptionalComment(comment)!;

        Status = WaiverStatus.Rejected;
        DecidedBy = normalizedActor;
        DecidedAt = at;
        DecisionNote = normalizedComment;
    }

    /// <summary>
    /// Marks the waiver executed. The caller must already have verified the approval record
    /// status, expiry, and idempotency rules in the application layer.
    /// </summary>
    public void MarkExecuted(ApprovalId approvalId, string actor, string idempotencyKey, DateTimeOffset at)
    {
        if (Status == WaiverStatus.Executed)
        {
            throw new InvalidStateTransitionException($"Waiver {Id} has already been executed.");
        }

        if (Status != WaiverStatus.Approved)
        {
            throw new ApprovalRequiredException($"Waiver {Id} cannot be executed while its status is {Status}.");
        }

        EnsureMatchingApproval(approvalId);

        if (string.IsNullOrWhiteSpace(idempotencyKey))
        {
            throw new DomainValidationException("An idempotency key is required to execute a waiver.");
        }

        var key = idempotencyKey.Trim();
        if (key.Length > 128 || key.Any(char.IsWhiteSpace))
        {
            throw new DomainValidationException("Idempotency key must be at most 128 characters and contain no whitespace.");
        }

        Status = WaiverStatus.Executed;
        ExecutedAt = at;
        ExecutedBy = NormalizeActor(actor);
        ExecutionIdempotencyKey = key;
    }

    /// <summary>
    /// Expires a pending request when its approval window elapsed without a decision.
    /// Expiry frees the fine for a new request.
    /// </summary>
    public void Expire(ApprovalId approvalId, DateTimeOffset at)
    {
        EnsurePendingApproval();
        EnsureMatchingApproval(approvalId);

        Status = WaiverStatus.Expired;
        DecidedBy = "system:expiry";
        DecidedAt = at;
        DecisionNote = "Approval window expired before a decision.";
    }

    /// <summary>
    /// Expires an approved request whose approval window elapsed before execution.
    /// The supervisor decision metadata is preserved and the fine is freed for a new request.
    /// </summary>
    public void ExpireApproved(ApprovalId approvalId, DateTimeOffset at)
    {
        if (Status != WaiverStatus.Approved)
        {
            throw new InvalidStateTransitionException($"Only an approved waiver can expire after approval; current status is {Status}.");
        }

        EnsureMatchingApproval(approvalId);

        Status = WaiverStatus.Expired;
        DecisionNote = "Approval window expired before execution.";
    }

    private void EnsurePendingApproval()
    {
        if (Status != WaiverStatus.PendingApproval)
        {
            throw new InvalidStateTransitionException($"Waiver {Id} cannot be decided while its status is {Status}.");
        }
    }

    private void EnsureMatchingApproval(ApprovalId approvalId)
    {
        if (approvalId != ApprovalId)
        {
            throw new ApprovalRequiredException("The approval record does not match this waiver.");
        }
    }

    public static string NormalizeActor(string actor)
    {
        if (string.IsNullOrWhiteSpace(actor))
        {
            throw new DomainValidationException("Actor is required.");
        }

        var trimmed = actor.Trim();
        if (trimmed.Length > 100)
        {
            throw new DomainValidationException("Actor cannot exceed 100 characters.");
        }

        return trimmed;
    }

    public static string? NormalizeOptionalComment(string? comment)
    {
        if (string.IsNullOrWhiteSpace(comment))
        {
            return null;
        }

        var trimmed = comment.Trim();
        if (trimmed.Length > 500)
        {
            throw new DomainValidationException("Comment cannot exceed 500 characters.");
        }

        return trimmed;
    }

    public static string RequireJsonObject(string? value, string errorMessage, int maxLength)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            throw new DomainValidationException(errorMessage);
        }

        if (value.Length > maxLength)
        {
            throw new DomainValidationException($"JSON evidence cannot exceed {maxLength} characters.");
        }

        try
        {
            using var document = JsonDocument.Parse(value);
            if (document.RootElement.ValueKind != JsonValueKind.Object)
            {
                throw new DomainValidationException(errorMessage);
            }
        }
        catch (JsonException)
        {
            throw new DomainValidationException(errorMessage);
        }

        return value;
    }

    private static bool IsUpperSnakeCase(string value) =>
        value.Length > 0 && value.All(c => char.IsUpper(c) || char.IsDigit(c) || c == '_');
}
