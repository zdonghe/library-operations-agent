using LibraryOps.Application.Contracts;

namespace LibraryOps.Api.Contracts;

public sealed record CreateWaiverDraftRequest(
    string FineId,
    decimal RequestedAmount,
    string ReasonCode,
    string Reason,
    IReadOnlyList<CitationInput> Citations,
    string EvidenceJson);

public sealed record DecisionRequest(string? Comment);

public sealed record ExecuteRequest(string ApprovalId, string IdempotencyKey);
