using System.Globalization;
using LibraryOps.Api.Contracts;
using LibraryOps.Application.Contracts;
using LibraryOps.Application.Services;
using LibraryOps.Domain.Exceptions;

namespace LibraryOps.Api.Endpoints;

/// <summary>
/// Versioned REST surface for the library operations service. Identity here is a plain
/// demo actor header (X-Actor), not authentication; real Entra ID auth is a documented
/// stretch (M8). Errors use RFC 7807 Problem Details via <see cref="Errors.DomainExceptionHandler"/>.
/// </summary>
public static class OpsEndpoints
{
    public const string InternalCallerHeader = "X-Internal-Caller";
    public const string InternalCallerValue = "library-agent-api";

    public static IEndpointRouteBuilder MapLibraryOpsEndpoints(this IEndpointRouteBuilder app)
    {
        ArgumentNullException.ThrowIfNull(app);

        var api = app.MapGroup("/api").WithTags("Library Ops");

        api.MapGet("/fines/{fineId}", async (string fineId, LibraryQueryService queries, CancellationToken ct) =>
                Results.Ok(await queries.GetFineAsync(fineId, ct)))
            .WithName("GetFine")
            .WithSummary("Get a fine record")
            .Produces<FineDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound);

        api.MapGet("/loans/{loanId}", async (string loanId, LibraryQueryService queries, CancellationToken ct) =>
                Results.Ok(await queries.GetLoanAsync(loanId, ct)))
            .WithName("GetLoan")
            .WithSummary("Get a loan record")
            .Produces<LoanDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound);

        api.MapGet("/members/{memberId}/summary", async (string memberId, LibraryQueryService queries, CancellationToken ct) =>
                Results.Ok(await queries.GetMemberSummaryAsync(memberId, ct)))
            .WithName("GetMemberSummary")
            .WithSummary("Get a minimal synthetic member summary")
            .Produces<MemberSummaryDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound);

        api.MapGet("/library-hours", async (string? date, LibraryQueryService queries, CancellationToken ct) =>
            {
                if (string.IsNullOrWhiteSpace(date) ||
                    !DateOnly.TryParseExact(date, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var parsed))
                {
                    throw new DomainValidationException("The date query parameter is required in YYYY-MM-DD format.");
                }

                return Results.Ok(await queries.GetLibraryHoursAsync(parsed, ct));
            })
            .WithName("GetLibraryHours")
            .WithSummary("Get opening hours or closure reason for a date")
            .Produces<LibraryHoursDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound);

        api.MapPost("/waivers/drafts", async (
                CreateWaiverDraftRequest request,
                HttpContext httpContext,
                FineWaiverService service,
                CancellationToken ct) =>
            {
                var command = new CreateWaiverDraftCommand(
                    request.FineId,
                    request.RequestedAmount,
                    request.ReasonCode,
                    request.Reason,
                    request.Citations,
                    request.EvidenceJson,
                    RequireActor(httpContext),
                    Correlation(httpContext));
                var waiver = await service.CreateWaiverDraftAsync(command, ct);
                return Results.Created($"/api/waivers/{waiver.WaiverId}", waiver);
            })
            .WithName("CreateWaiverDraft")
            .WithSummary("Create a pending waiver draft and its pending approval (no balance change)")
            .Accepts<CreateWaiverDraftRequest>("application/json")
            .Produces<WaiverDto>(StatusCodes.Status201Created)
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound)
            .ProducesProblem(StatusCodes.Status409Conflict);

        api.MapGet("/waivers/{waiverId}", async (string waiverId, LibraryQueryService queries, CancellationToken ct) =>
                Results.Ok(await queries.GetWaiverAsync(waiverId, ct)))
            .WithName("GetWaiver")
            .WithSummary("Get a waiver by id")
            .Produces<WaiverDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound);

        api.MapGet("/approvals", async (string? status, LibraryQueryService queries, CancellationToken ct) =>
            {
                if (!string.IsNullOrWhiteSpace(status) && !status.Equals("Pending", StringComparison.OrdinalIgnoreCase))
                {
                    throw new DomainValidationException("Only status=Pending is supported by this endpoint.");
                }

                return Results.Ok(await queries.GetPendingApprovalsAsync(ct));
            })
            .WithName("ListPendingApprovals")
            .WithSummary("List pending, unexpired approvals with waiver, fine, and loan summaries")
            .Produces<IReadOnlyList<ApprovalDetailDto>>()
            .ProducesProblem(StatusCodes.Status400BadRequest);

        api.MapGet("/approvals/{approvalId}", async (string approvalId, LibraryQueryService queries, CancellationToken ct) =>
                Results.Ok(await queries.GetApprovalAsync(approvalId, ct)))
            .WithName("GetApproval")
            .WithSummary("Get an approval with waiver, fine, and loan details")
            .Produces<ApprovalDetailDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound);

        api.MapPost("/waivers/{waiverId}/approve", async (
                string waiverId,
                DecisionRequest request,
                HttpContext httpContext,
                FineWaiverService service,
                CancellationToken ct) =>
            {
                var command = new ApproveWaiverCommand(waiverId, RequireActor(httpContext), request.Comment, Correlation(httpContext));
                return Results.Ok(await service.ApproveAsync(command, ct));
            })
            .WithName("ApproveWaiver")
            .WithSummary("Approve a pending waiver as a supervisor (idempotent for repeated approval)")
            .Accepts<DecisionRequest>("application/json")
            .Produces<ApprovalDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound)
            .ProducesProblem(StatusCodes.Status409Conflict);

        api.MapPost("/waivers/{waiverId}/reject", async (
                string waiverId,
                DecisionRequest request,
                HttpContext httpContext,
                FineWaiverService service,
                CancellationToken ct) =>
            {
                var command = new RejectWaiverCommand(waiverId, RequireActor(httpContext), request.Comment ?? string.Empty, Correlation(httpContext));
                return Results.Ok(await service.RejectAsync(command, ct));
            })
            .WithName("RejectWaiver")
            .WithSummary("Reject a pending waiver as a supervisor (comment required; terminal)")
            .Accepts<DecisionRequest>("application/json")
            .Produces<ApprovalDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound)
            .ProducesProblem(StatusCodes.Status409Conflict);

        api.MapPost("/waivers/{waiverId}/execute", async (
                string waiverId,
                ExecuteRequest request,
                HttpContext httpContext,
                FineWaiverService service,
                CancellationToken ct) =>
            {
                var command = new ExecuteWaiverCommand(
                    waiverId,
                    request.ApprovalId,
                    request.IdempotencyKey,
                    RequireActor(httpContext),
                    Correlation(httpContext));
                return Results.Ok(await service.ExecuteAsync(command, ct));
            })
            .WithName("ExecuteWaiver")
            .WithSummary("Internal caller only: execute an approved waiver exactly once")
            .WithDescription("Reserved for the internal agent BFF. Requires the X-Internal-Caller marker header; in Azure the ops service uses internal ingress so this route is not reachable from the internet. The approval record, expiry, and idempotency key are enforced server-side regardless of caller.")
            .Accepts<ExecuteRequest>("application/json")
            .Produces<ExecutionResultDto>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status403Forbidden)
            .ProducesProblem(StatusCodes.Status404NotFound)
            .ProducesProblem(StatusCodes.Status409Conflict)
            .AddEndpointFilter(async (invocationContext, next) =>
            {
                var headers = invocationContext.HttpContext.Request.Headers;
                if (!headers.TryGetValue(InternalCallerHeader, out var values) ||
                    !string.Equals(values.FirstOrDefault(), InternalCallerValue, StringComparison.Ordinal))
                {
                    return Results.Problem(
                        statusCode: StatusCodes.Status403Forbidden,
                        title: "Internal endpoint",
                        detail: "This endpoint is reserved for the internal agent BFF.",
                        type: "https://library-operations-agent.invalid/problems/internal_only",
                        extensions: new Dictionary<string, object?>
                        {
                            ["code"] = "internal_only",
                            ["traceId"] = invocationContext.HttpContext.TraceIdentifier,
                        });
                }

                return await next(invocationContext);
            });

        api.MapGet("/waivers/{waiverId}/audit", async (string waiverId, LibraryQueryService queries, CancellationToken ct) =>
                Results.Ok(await queries.GetAuditTrailAsync(waiverId, ct)))
            .WithName("GetWaiverAuditTrail")
            .WithSummary("Get the ordered append-only audit trail for a waiver")
            .Produces<IReadOnlyList<AuditEventDto>>()
            .ProducesProblem(StatusCodes.Status400BadRequest)
            .ProducesProblem(StatusCodes.Status404NotFound);

        return app;
    }

    private static string RequireActor(HttpContext httpContext)
    {
        var actor = httpContext.Request.Headers["X-Actor"].FirstOrDefault();
        if (string.IsNullOrWhiteSpace(actor))
        {
            throw new DomainValidationException("The X-Actor header is required for this operation (demo identity header, not authentication).");
        }

        return actor;
    }

    private static string Correlation(HttpContext httpContext) =>
        httpContext.Request.Headers["X-Correlation-Id"].FirstOrDefault() ?? string.Empty;
}
