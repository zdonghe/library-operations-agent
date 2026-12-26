using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.Domain.Entities;

/// <summary>
/// Append-only audit event. There are no update or delete operations on this type, and the
/// database carries a trigger that rejects UPDATE and DELETE statements.
/// Payloads are synthetic and redacted by construction (ids, amounts, statuses only).
/// </summary>
public sealed class AuditEvent
{
    public long Id { get; private set; }
    public string AggregateType { get; private set; }
    public string AggregateId { get; private set; }
    public string EventType { get; private set; }
    public string Actor { get; private set; }
    public string CorrelationId { get; private set; }
    public DateTimeOffset OccurredAt { get; private set; }
    public string PayloadJson { get; private set; }

    private AuditEvent()
    {
        AggregateType = string.Empty;
        AggregateId = string.Empty;
        EventType = string.Empty;
        Actor = string.Empty;
        CorrelationId = string.Empty;
        PayloadJson = "{}";
    }

    public static AuditEvent Create(
        string aggregateType,
        string aggregateId,
        string eventType,
        string actor,
        string correlationId,
        DateTimeOffset occurredAt,
        string payloadJson)
    {
        if (string.IsNullOrWhiteSpace(aggregateType) || aggregateType.Length > 40)
        {
            throw new DomainValidationException("Audit aggregate type is required and must be at most 40 characters.");
        }

        if (string.IsNullOrWhiteSpace(aggregateId) || aggregateId.Length > 64)
        {
            throw new DomainValidationException("Audit aggregate id is required and must be at most 64 characters.");
        }

        if (string.IsNullOrWhiteSpace(eventType) || eventType.Length > 80 || !eventType.All(c => char.IsLower(c) || char.IsDigit(c) || c is '.' or '_'))
        {
            throw new DomainValidationException("Audit event type must be lowercase letters, digits, dots, or underscores, up to 80 characters.");
        }

        var normalizedActor = WaiverRequest.NormalizeActor(actor);

        if (string.IsNullOrWhiteSpace(correlationId) || correlationId.Length > 100)
        {
            throw new DomainValidationException("Audit correlation id is required and must be at most 100 characters.");
        }

        var payload = WaiverRequest.RequireJsonObject(payloadJson, "Audit payload must be a JSON object.", maxLength: 4_000);

        return new AuditEvent
        {
            AggregateType = aggregateType.Trim(),
            AggregateId = aggregateId.Trim(),
            EventType = eventType,
            Actor = normalizedActor,
            CorrelationId = correlationId.Trim(),
            OccurredAt = occurredAt,
            PayloadJson = payload,
        };
    }
}
