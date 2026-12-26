using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Domain.Entities;

public enum ApprovalStatus
{
    Pending,
    Approved,
    Rejected,
    Expired,
}

/// <summary>
/// A supervisor decision record for a waiver. This aggregate is the deterministic
/// authority boundary: no model output can set its status. Approvals are decided at most
/// once and expire after a fixed window.
/// </summary>
public sealed class Approval
{
    public ApprovalId Id { get; private set; }
    public WaiverId WaiverId { get; private set; }
    public ApprovalStatus Status { get; private set; }
    public DateTimeOffset CreatedAt { get; private set; }
    public DateTimeOffset ExpiresAt { get; private set; }
    public string? DecidedBy { get; private set; }
    public DateTimeOffset? DecidedAt { get; private set; }
    public string? Comment { get; private set; }
    public byte[] RowVersion { get; private set; } = [];

    private Approval()
    {
        WaiverId = default;
    }

    public static Approval CreateRequest(ApprovalId id, WaiverId waiverId, DateTimeOffset createdAt, DateTimeOffset expiresAt)
    {
        if (expiresAt <= createdAt)
        {
            throw new DomainValidationException("Approval expiry must be after the request creation time.");
        }

        return new Approval
        {
            Id = id,
            WaiverId = waiverId,
            Status = ApprovalStatus.Pending,
            CreatedAt = createdAt,
            ExpiresAt = expiresAt,
        };
    }

    public bool IsExpired(DateTimeOffset at) => at > ExpiresAt;

    public void Approve(string actor, string? comment, DateTimeOffset at)
    {
        EnsurePending();
        EnsureNotExpired(at);

        Status = ApprovalStatus.Approved;
        DecidedBy = WaiverRequest.NormalizeActor(actor);
        DecidedAt = at;
        Comment = WaiverRequest.NormalizeOptionalComment(comment);
    }

    public void Reject(string actor, string comment, DateTimeOffset at)
    {
        EnsurePending();
        EnsureNotExpired(at);

        if (string.IsNullOrWhiteSpace(comment))
        {
            throw new DomainValidationException("A rejection comment is required.");
        }

        Status = ApprovalStatus.Rejected;
        DecidedBy = WaiverRequest.NormalizeActor(actor);
        DecidedAt = at;
        Comment = WaiverRequest.NormalizeOptionalComment(comment);
    }

    /// <summary>
    /// Expires an approval that was granted but not executed before its expiry time.
    /// The decision metadata is preserved so the history remains accurate.
    /// </summary>
    public void ExpireApproved(DateTimeOffset at)
    {
        if (Status != ApprovalStatus.Approved)
        {
            throw new InvalidStateTransitionException($"Only an approved approval can expire after approval; current status is {Status}.");
        }

        if (!IsExpired(at))
        {
            throw new InvalidStateTransitionException("An approval cannot expire before its expiry time.");
        }

        Status = ApprovalStatus.Expired;
    }

    /// <summary>Marks a pending approval as expired. Only the application layer calls this for display/persistence.</summary>
    public void Expire(DateTimeOffset at)
    {
        EnsurePending();
        if (!IsExpired(at))
        {
            throw new InvalidStateTransitionException("An approval cannot expire before its expiry time.");
        }

        Status = ApprovalStatus.Expired;
    }

    private void EnsurePending()
    {
        if (Status != ApprovalStatus.Pending)
        {
            throw new InvalidStateTransitionException($"Approval {Id} cannot be decided while its status is {Status}.");
        }
    }

    private void EnsureNotExpired(DateTimeOffset at)
    {
        if (IsExpired(at))
        {
            throw new ApprovalExpiredException($"Approval {Id} expired at {ExpiresAt:O}.");
        }
    }
}
