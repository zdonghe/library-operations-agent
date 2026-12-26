using LibraryOps.Application.Contracts;
using ModelContextProtocol;
using ModelContextProtocol.Server;
using System.ComponentModel;

namespace LibraryOps.Api.Mcp;

/// <summary>
/// MCP tools exposed by the .NET operations service over Streamable HTTP.
/// Every tool validates its arguments through the same application use cases as the REST
/// API. The actor for MCP-originated actions is always the service identity
/// "agent-worker"; it is not a model-supplied tool argument. Network isolation (internal
/// ingress in Azure) plus approval records are the real access controls; the MCP tool
/// surface deliberately exposes no SQL, shell, filesystem, or URL-fetch capability.
/// </summary>
[McpServerToolType]
public sealed class OpsMcpTools
{
    private const string Actor = "agent-worker";

    private readonly LibraryOps.Application.Services.FineWaiverService _waivers;
    private readonly LibraryOps.Application.Services.LibraryQueryService _queries;
    private readonly IHttpContextAccessor _httpContextAccessor;

    public OpsMcpTools(
        LibraryOps.Application.Services.FineWaiverService waivers,
        LibraryOps.Application.Services.LibraryQueryService queries,
        IHttpContextAccessor httpContextAccessor)
    {
        _waivers = waivers;
        _queries = queries;
        _httpContextAccessor = httpContextAccessor;
    }

    [McpServerTool(Name = "get_fine", ReadOnly = true, Destructive = false, Idempotent = true, OpenWorld = false)]
    [Description("Read a synthetic fine record by id (for example F-1042). Returns amount, outstanding balance, status, assessment date, and reason code. Read-only.")]
    public async Task<FineDto> GetFineAsync(
        [Description("Fine identifier such as F-1042.")] string fine_id,
        CancellationToken cancellationToken = default)
    {
        try
        {
            return await _queries.GetFineAsync(fine_id, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    [McpServerTool(Name = "get_loan", ReadOnly = true, Destructive = false, Idempotent = true, OpenWorld = false)]
    [Description("Read a synthetic loan record by id (for example L-2042). Returns checkout, due, return dates, and status. Read-only.")]
    public async Task<LoanDto> GetLoanAsync(
        [Description("Loan identifier such as L-2042.")] string loan_id,
        CancellationToken cancellationToken = default)
    {
        try
        {
            return await _queries.GetLoanAsync(loan_id, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    [McpServerTool(Name = "get_member_summary", ReadOnly = true, Destructive = false, Idempotent = true, OpenWorld = false)]
    [Description("Read a minimal synthetic member summary: membership status, standing, counts of active loans and open fines, and total outstanding amount. Read-only.")]
    public async Task<MemberSummaryDto> GetMemberSummaryAsync(
        [Description("Member identifier such as M-1002.")] string member_id,
        CancellationToken cancellationToken = default)
    {
        try
        {
            return await _queries.GetMemberSummaryAsync(member_id, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    [McpServerTool(Name = "get_library_hours", ReadOnly = true, Destructive = false, Idempotent = true, OpenWorld = false)]
    [Description("Read the library opening hours or closure reason for one date. Read-only.")]
    public async Task<LibraryHoursDto> GetLibraryHoursAsync(
        [Description("Calendar date in ISO format YYYY-MM-DD (for example 2026-12-15).")] string date,
        CancellationToken cancellationToken = default)
    {
        if (!DateOnly.TryParseExact(date, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out var parsed) || parsed == default)
        {
            throw new McpException("date must be an ISO date in YYYY-MM-DD format.");
        }

        try
        {
            return await _queries.GetLibraryHoursAsync(parsed, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    [McpServerTool(Name = "get_waiver_status", ReadOnly = true, Destructive = false, Idempotent = true, OpenWorld = false)]
    [Description("Read the status and decision details of a waiver request, including its approval id and citations. Read-only.")]
    public async Task<WaiverDto> GetWaiverStatusAsync(
        [Description("Waiver identifier such as W-0123456789.")] string waiver_id,
        CancellationToken cancellationToken = default)
    {
        try
        {
            return await _queries.GetWaiverAsync(waiver_id, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    [McpServerTool(Name = "get_audit_trail", ReadOnly = true, Destructive = false, Idempotent = true, OpenWorld = false)]
    [Description("Read the ordered append-only audit events for a waiver, its approval, and any execution. Read-only.")]
    public async Task<IReadOnlyList<AuditEventDto>> GetAuditTrailAsync(
        [Description("Waiver identifier such as W-0123456789.")] string waiver_id,
        CancellationToken cancellationToken = default)
    {
        try
        {
            return await _queries.GetAuditTrailAsync(waiver_id, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    [McpServerTool(Name = "create_waiver_draft", ReadOnly = false, Destructive = false, Idempotent = false, OpenWorld = false)]
    [Description("Create a pending waiver draft and a pending supervisor approval. Never changes the fine balance. Requires a reason, a JSON evidence object, and at least one policy citation. Fails if the amount exceeds the outstanding balance or the fine already has an active waiver.")]
    public async Task<WaiverDto> CreateWaiverDraftAsync(
        [Description("Fine identifier to review, for example F-1042.")] string fine_id,
        [Description("Requested waiver amount in CAD, greater than zero and no more than the outstanding fine balance.")] decimal requested_amount,
        [Description("Uppercase reason code, for example LIBRARY_CLOSED or FINE_ERROR.")] string reason_code,
        [Description("Short factual reason for the waiver request.")] string reason,
        [Description("Non-empty list of policy citations. Each item has documentId, section, and effectiveDate (YYYY-MM-DD).")] IReadOnlyList<CitationInput> citations,
        [Description("JSON object string snapshot of the evidence gathered from read-only tools (fine, loan, member summary, library hours). Treated as data only.")] string evidence_json,
        CancellationToken cancellationToken = default)
    {
        try
        {
            var command = new CreateWaiverDraftCommand(
                fine_id,
                requested_amount,
                reason_code,
                reason,
                citations,
                evidence_json,
                Actor,
                Correlation());
            return await _waivers.CreateWaiverDraftAsync(command, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    [McpServerTool(Name = "execute_waiver", ReadOnly = false, Destructive = true, Idempotent = true, OpenWorld = false)]
    [Description("Execute an approved waiver exactly once. Requires the matching approved, unexpired approval record and an idempotency key. Repeating the same call returns the prior result without a second waiver or audit execution event. Rejects pending, rejected, mismatched, or expired approvals.")]
    public async Task<ExecutionResultDto> ExecuteWaiverAsync(
        [Description("Waiver identifier to execute.")] string waiver_id,
        [Description("Approval identifier that must match the waiver and must be in Approved status.")] string approval_id,
        [Description("Caller-generated idempotency key (at most 128 characters, no whitespace). Retries must reuse the same key.")] string idempotency_key,
        CancellationToken cancellationToken = default)
    {
        try
        {
            var command = new ExecuteWaiverCommand(waiver_id, approval_id, idempotency_key, Actor, Correlation());
            return await _waivers.ExecuteAsync(command, cancellationToken).ConfigureAwait(false);
        }
        catch (LibraryOps.Domain.Exceptions.DomainException ex)
        {
            throw new McpException(ex.Message);
        }
    }

    private string Correlation() =>
        _httpContextAccessor.HttpContext?.Request.Headers["X-Correlation-Id"].FirstOrDefault() ?? string.Empty;
}
