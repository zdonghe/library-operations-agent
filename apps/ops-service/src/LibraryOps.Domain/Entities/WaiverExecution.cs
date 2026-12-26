using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Domain.Entities;

/// <summary>
/// Immutable record of one successful waiver execution. Database constraints enforce a
/// unique execution per waiver and a unique idempotency key, making retries safe.
/// </summary>
public sealed class WaiverExecution
{
    public ExecutionId Id { get; private set; }
    public WaiverId WaiverId { get; private set; }
    public ApprovalId ApprovalId { get; private set; }
    public FineId FineId { get; private set; }
    public string IdempotencyKey { get; private set; }
    public Money Amount { get; private set; }
    public string ExecutedBy { get; private set; }
    public DateTimeOffset ExecutedAt { get; private set; }

    private WaiverExecution()
    {
        WaiverId = default;
        ApprovalId = default;
        FineId = default;
        IdempotencyKey = string.Empty;
        Amount = Money.Zero;
        ExecutedBy = string.Empty;
    }

    public static WaiverExecution Record(
        ExecutionId id,
        WaiverId waiverId,
        ApprovalId approvalId,
        FineId fineId,
        string idempotencyKey,
        Money amount,
        string executedBy,
        DateTimeOffset executedAt)
    {
        if (string.IsNullOrWhiteSpace(idempotencyKey))
        {
            throw new DomainValidationException("An idempotency key is required.");
        }

        var key = idempotencyKey.Trim();
        if (key.Length > 128 || key.Any(char.IsWhiteSpace))
        {
            throw new DomainValidationException("Idempotency key must be at most 128 characters and contain no whitespace.");
        }

        if (amount.Amount <= 0m)
        {
            throw new DomainValidationException("Executed waiver amount must be positive.");
        }

        return new WaiverExecution
        {
            Id = id,
            WaiverId = waiverId,
            ApprovalId = approvalId,
            FineId = fineId,
            IdempotencyKey = key,
            Amount = amount,
            ExecutedBy = WaiverRequest.NormalizeActor(executedBy),
            ExecutedAt = executedAt,
        };
    }
}
