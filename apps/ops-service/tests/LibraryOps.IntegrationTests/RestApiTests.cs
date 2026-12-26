using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using LibraryOps.IntegrationTests.Support;

namespace LibraryOps.IntegrationTests;

[Collection(IntegrationCollection.Name)]
public sealed class RestApiTests
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
    private readonly IntegrationEnvironment _env;

    public RestApiTests(IntegrationEnvironment environment) => _env = environment;

    private HttpClient NewClient(string? actor = null, string? correlationId = null)
    {
        var client = new HttpClient { BaseAddress = new Uri(_env.BaseUrl), Timeout = TimeSpan.FromSeconds(30) };
        if (actor is not null)
        {
            client.DefaultRequestHeaders.Add("X-Actor", actor);
        }

        if (correlationId is not null)
        {
            client.DefaultRequestHeaders.Add("X-Correlation-Id", correlationId);
        }

        return client;
    }

    private static StringContent Json(object value) =>
        new(JsonSerializer.Serialize(value, JsonOptions), Encoding.UTF8, "application/json");

    private static object DraftBody(string fineId, decimal amount) => new
    {
        fineId,
        requestedAmount = amount,
        reasonCode = "LIBRARY_CLOSED",
        reason = "Library was closed on the assessment date.",
        citations = new[] { new { documentId = "FIN-WAIVER-2026", section = "4.2", effectiveDate = "2026-01-15" } },
        evidenceJson = "{\"note\":\"synthetic evidence\"}",
    };

    private static async Task<JsonElement> ReadJsonAsync(HttpResponseMessage response)
    {
        var text = await response.Content.ReadAsStringAsync();
        return JsonDocument.Parse(text).RootElement.Clone();
    }

    [Fact]
    public async Task Health_endpoints_and_openapi_document_are_available()
    {
        using var client = NewClient();

        using var live = await client.GetAsync("/health/live");
        Assert.Equal(HttpStatusCode.OK, live.StatusCode);
        var liveJson = await ReadJsonAsync(live);
        Assert.Equal("Healthy", liveJson.GetProperty("status").GetString());

        using var ready = await client.GetAsync("/health/ready");
        Assert.Equal(HttpStatusCode.OK, ready.StatusCode);
        var readyJson = await ReadJsonAsync(ready);
        Assert.Equal("Healthy", readyJson.GetProperty("status").GetString());
        Assert.Contains(readyJson.GetProperty("checks").EnumerateArray(), c => c.GetProperty("name").GetString() == "sql");

        using var openApi = await client.GetAsync("/openapi/v1.json");
        Assert.Equal(HttpStatusCode.OK, openApi.StatusCode);
        var document = await ReadJsonAsync(openApi);
        Assert.StartsWith("3.", document.GetProperty("openapi").GetString(), StringComparison.Ordinal);
        var paths = document.GetProperty("paths").EnumerateObject().Select(p => p.Name).ToArray();
        Assert.Equal(12, paths.Length);
        Assert.Contains("/api/waivers/{waiverId}/execute", paths);
        Assert.Contains("/api/waivers/{waiverId}/approve", paths);
        Assert.Contains("/api/waivers/{waiverId}/audit", paths);
        Assert.Contains("/api/approvals", paths);
    }

    [Fact]
    public async Task Read_endpoints_return_seed_records_and_rfc7807_errors()
    {
        using var client = NewClient();

        using var fineResponse = await client.GetAsync("/api/fines/F-1122");
        Assert.Equal(HttpStatusCode.OK, fineResponse.StatusCode);
        var fine = await ReadJsonAsync(fineResponse);
        Assert.Equal("F-1122", fine.GetProperty("fineId").GetString());
        Assert.Equal(13.25m, fine.GetProperty("outstandingAmount").GetDecimal());
        Assert.Equal("Open", fine.GetProperty("status").GetString());
        Assert.Equal("CAD", fine.GetProperty("currency").GetString());

        using var loanResponse = await client.GetAsync("/api/loans/L-2042");
        Assert.Equal(HttpStatusCode.OK, loanResponse.StatusCode);
        var loan = await ReadJsonAsync(loanResponse);
        Assert.Equal("2026-12-15", loan.GetProperty("dueOn").GetString());
        Assert.Equal("Returned", loan.GetProperty("status").GetString());

        using var memberResponse = await client.GetAsync("/api/members/M-1002/summary");
        Assert.Equal(HttpStatusCode.OK, memberResponse.StatusCode);
        var member = await ReadJsonAsync(memberResponse);
        Assert.Contains("synthetic", member.GetProperty("displayName").GetString(), StringComparison.OrdinalIgnoreCase);
        Assert.Equal("M-1002", member.GetProperty("memberId").GetString());

        using var hoursResponse = await client.GetAsync("/api/library-hours?date=2026-12-15");
        Assert.Equal(HttpStatusCode.OK, hoursResponse.StatusCode);
        var hours = await ReadJsonAsync(hoursResponse);
        Assert.True(hours.GetProperty("isClosed").GetBoolean());
        Assert.Contains("synthetic", hours.GetProperty("closureReason").GetString(), StringComparison.OrdinalIgnoreCase);

        using var missingFine = await client.GetAsync("/api/fines/F-9999");
        await AssertProblemAsync(missingFine, HttpStatusCode.NotFound, "not_found");

        using var badDate = await client.GetAsync("/api/library-hours?date=15-12-2026");
        await AssertProblemAsync(badDate, HttpStatusCode.BadRequest, "validation_failed");

        using var badId = await client.GetAsync("/api/fines/bad%20id");
        await AssertProblemAsync(badId, HttpStatusCode.BadRequest, "validation_failed");

        using var badStatus = await client.GetAsync("/api/approvals?status=Approved");
        await AssertProblemAsync(badStatus, HttpStatusCode.BadRequest, "validation_failed");

        using var unknownRoute = await client.GetAsync("/api/does-not-exist");
        Assert.Equal(HttpStatusCode.NotFound, unknownRoute.StatusCode);
        Assert.Equal("application/problem+json", unknownRoute.Content.Headers.ContentType?.MediaType);
    }

    [Fact]
    public async Task Draft_and_approval_flow_executes_once_and_audit_trail_is_ordered()
    {
        using var staff = NewClient("staff-1", "corr-rest-happy");
        using var draftResponse = await staff.PostAsync("/api/waivers/drafts", Json(DraftBody("F-1042", 12.00m)));
        Assert.Equal(HttpStatusCode.Created, draftResponse.StatusCode);
        var waiver = await ReadJsonAsync(draftResponse);
        var waiverId = waiver.GetProperty("waiverId").GetString()!;
        var approvalId = waiver.GetProperty("approvalId").GetString()!;
        Assert.Equal("PendingApproval", waiver.GetProperty("status").GetString());
        Assert.Equal($"/api/waivers/{waiverId}", draftResponse.Headers.Location?.OriginalString);

        using var pendingResponse = await staff.GetAsync("/api/approvals?status=Pending");
        Assert.Equal(HttpStatusCode.OK, pendingResponse.StatusCode);
        var pending = await ReadJsonAsync(pendingResponse);
        var pendingItem = pending.EnumerateArray().Single(p => p.GetProperty("approval").GetProperty("waiverId").GetString() == waiverId);
        Assert.Equal(approvalId, pendingItem.GetProperty("approval").GetProperty("approvalId").GetString());
        Assert.Equal(12.00m, pendingItem.GetProperty("fine").GetProperty("outstandingAmount").GetDecimal());

        using var detailResponse = await staff.GetAsync($"/api/approvals/{approvalId}");
        Assert.Equal(HttpStatusCode.OK, detailResponse.StatusCode);

        // External callers cannot invoke the internal execute endpoint.
        using var spoofedExecute = new HttpRequestMessage(HttpMethod.Post, $"/api/waivers/{waiverId}/execute")
        {
            Content = Json(new { approvalId, idempotencyKey = "rest-idem-1" }),
        };
        spoofedExecute.Headers.Add("X-Actor", "agent-worker");
        using var spoofedResponse = await staff.SendAsync(spoofedExecute);
        await AssertProblemAsync(spoofedResponse, HttpStatusCode.Forbidden, "internal_only");

        // Direct internal caller cannot execute before approval exists.
        using var prematureResponse = await PostInternalExecuteAsync(waiverId, approvalId, "rest-idem-1");
        await AssertProblemAsync(prematureResponse, HttpStatusCode.Conflict, "approval_required");

        using var supervisor = NewClient("sup-1", "corr-rest-approve");
        using var approveResponse = await supervisor.PostAsync($"/api/waivers/{waiverId}/approve", Json(new { comment = "Verified policy 4.2." }));
        Assert.Equal(HttpStatusCode.OK, approveResponse.StatusCode);
        var approval = await ReadJsonAsync(approveResponse);
        Assert.Equal("Approved", approval.GetProperty("status").GetString());
        Assert.Equal("sup-1", approval.GetProperty("decidedBy").GetString());

        using var duplicateApprove = await NewClient("sup-2").PostAsync($"/api/waivers/{waiverId}/approve", Json(new { comment = "Second click." }));
        Assert.Equal(HttpStatusCode.OK, duplicateApprove.StatusCode);
        var duplicateApproval = await ReadJsonAsync(duplicateApprove);
        Assert.Equal("Approved", duplicateApproval.GetProperty("status").GetString());
        Assert.Equal("sup-1", duplicateApproval.GetProperty("decidedBy").GetString());

        using var firstExecute = await PostInternalExecuteAsync(waiverId, approvalId, "rest-idem-1");
        Assert.Equal(HttpStatusCode.OK, firstExecute.StatusCode);
        var result = await ReadJsonAsync(firstExecute);
        var executionId = result.GetProperty("executionId").GetString();
        Assert.False(result.GetProperty("replayed").GetBoolean());
        Assert.Equal(12.00m, result.GetProperty("amountWaived").GetDecimal());
        Assert.Equal(0m, result.GetProperty("remainingOutstanding").GetDecimal());
        Assert.Equal("Waived", result.GetProperty("fineStatus").GetString());

        using var replayExecute = await PostInternalExecuteAsync(waiverId, approvalId, "rest-idem-1");
        Assert.Equal(HttpStatusCode.OK, replayExecute.StatusCode);
        var replay = await ReadJsonAsync(replayExecute);
        Assert.True(replay.GetProperty("replayed").GetBoolean());
        Assert.Equal(executionId, replay.GetProperty("executionId").GetString());

        using var fineAfter = await staff.GetAsync("/api/fines/F-1042");
        var fineJson = await ReadJsonAsync(fineAfter);
        Assert.Equal(0m, fineJson.GetProperty("outstandingAmount").GetDecimal());
        Assert.Equal("Waived", fineJson.GetProperty("status").GetString());

        using var auditResponse = await staff.GetAsync($"/api/waivers/{waiverId}/audit");
        Assert.Equal(HttpStatusCode.OK, auditResponse.StatusCode);
        var audit = (await ReadJsonAsync(auditResponse)).EnumerateArray().ToList();
        Assert.Equal(
            ["waiver.created", "approval.requested", "approval.approved", "waiver.approved", "waiver.executed", "fine.waived", "execution.recorded"],
            audit.Select(a => a.GetProperty("eventType").GetString()!).ToArray());
        var ids = audit.Select(a => a.GetProperty("id").GetInt64()).ToArray();
        Assert.Equal(ids.OrderBy(i => i), ids);

        using var pendingAfter = await staff.GetAsync("/api/approvals?status=Pending");
        var pendingAfterJson = await ReadJsonAsync(pendingAfter);
        Assert.DoesNotContain(pendingAfterJson.EnumerateArray(), p => p.GetProperty("approval").GetProperty("waiverId").GetString() == waiverId);
    }

    [Fact]
    public async Task Rejection_requires_comment_is_terminal_and_does_not_change_balance()
    {
        using var staff = NewClient("staff-1", "corr-rest-reject");
        using var draftResponse = await staff.PostAsync("/api/waivers/drafts", Json(DraftBody("F-1112", 22.00m)));
        Assert.Equal(HttpStatusCode.Created, draftResponse.StatusCode);
        var waiver = await ReadJsonAsync(draftResponse);
        var waiverId = waiver.GetProperty("waiverId").GetString()!;
        var approvalId = waiver.GetProperty("approvalId").GetString()!;

        using var supervisor = NewClient("sup-1");
        using var rejectWithoutComment = await supervisor.PostAsync($"/api/waivers/{waiverId}/reject", Json(new { comment = "   " }));
        await AssertProblemAsync(rejectWithoutComment, HttpStatusCode.BadRequest, "validation_failed");

        using var rejectResponse = await supervisor.PostAsync($"/api/waivers/{waiverId}/reject", Json(new { comment = "Closure exception does not apply to this fine." }));
        Assert.Equal(HttpStatusCode.OK, rejectResponse.StatusCode);
        var rejection = await ReadJsonAsync(rejectResponse);
        Assert.Equal("Rejected", rejection.GetProperty("status").GetString());

        using var approveAfterReject = await supervisor.PostAsync($"/api/waivers/{waiverId}/approve", Json(new { comment = "late" }));
        await AssertProblemAsync(approveAfterReject, HttpStatusCode.Conflict, "invalid_state_transition");

        using var executeAfterReject = await PostInternalExecuteAsync(waiverId, approvalId, "reject-idem-1");
        await AssertProblemAsync(executeAfterReject, HttpStatusCode.Conflict, "approval_required");

        using var fineResponse = await staff.GetAsync("/api/fines/F-1112");
        var fine = await ReadJsonAsync(fineResponse);
        Assert.Equal(22.00m, fine.GetProperty("outstandingAmount").GetDecimal());
        Assert.Equal("Open", fine.GetProperty("status").GetString());

        using var auditResponse = await staff.GetAsync($"/api/waivers/{waiverId}/audit");
        var audit = await ReadJsonAsync(auditResponse);
        Assert.Equal(
            ["waiver.created", "approval.requested", "approval.rejected", "waiver.rejected"],
            audit.EnumerateArray().Select(a => a.GetProperty("eventType").GetString()!).ToArray());
    }

    [Fact]
    public async Task Draft_validation_and_missing_actor_return_problem_details()
    {
        using var anonymous = NewClient();
        using var noActor = await anonymous.PostAsync("/api/waivers/drafts", Json(DraftBody("F-1101", 18.75m)));
        await AssertProblemAsync(noActor, HttpStatusCode.BadRequest, "validation_failed");

        using var staff = NewClient("staff-1");
        using var tooLarge = await staff.PostAsync("/api/waivers/drafts", Json(DraftBody("F-1101", 18.76m)));
        await AssertProblemAsync(tooLarge, HttpStatusCode.BadRequest, "validation_failed");

        using var unknownFine = await staff.PostAsync("/api/waivers/drafts", Json(DraftBody("F-9999", 1m)));
        await AssertProblemAsync(unknownFine, HttpStatusCode.NotFound, "not_found");

        using var paidFine = await staff.PostAsync("/api/waivers/drafts", Json(DraftBody("F-1108", 1m)));
        await AssertProblemAsync(paidFine, HttpStatusCode.Conflict, "invalid_state_transition");

        using var malformed = await staff.PostAsync("/api/waivers/drafts", new StringContent("{not json", Encoding.UTF8, "application/json"));
        Assert.Equal(HttpStatusCode.BadRequest, malformed.StatusCode);
        Assert.Equal("application/problem+json", malformed.Content.Headers.ContentType?.MediaType);
    }

    private async Task<HttpResponseMessage> PostInternalExecuteAsync(string waiverId, string approvalId, string idempotencyKey)
    {
        var request = new HttpRequestMessage(HttpMethod.Post, $"/api/waivers/{waiverId}/execute")
        {
            Content = Json(new { approvalId, idempotencyKey }),
        };
        request.Headers.Add("X-Actor", "agent-worker");
        request.Headers.Add("X-Correlation-Id", "corr-rest-execute");
        request.Headers.Add("X-Internal-Caller", "library-agent-api");
        using var client = NewClient();
        return await client.SendAsync(request);
    }

    private static async Task AssertProblemAsync(HttpResponseMessage response, HttpStatusCode expectedStatus, string expectedCode)
    {
        Assert.Equal(expectedStatus, response.StatusCode);
        Assert.Equal("application/problem+json", response.Content.Headers.ContentType?.MediaType);
        var problem = await ReadJsonAsync(response);
        Assert.Equal((int)expectedStatus, problem.GetProperty("status").GetInt32());
        Assert.True(problem.TryGetProperty("title", out var title) && !string.IsNullOrWhiteSpace(title.GetString()));
        Assert.True(problem.TryGetProperty("detail", out var detail) && !string.IsNullOrWhiteSpace(detail.GetString()));
        Assert.True(problem.TryGetProperty("type", out var type) && type.GetString()!.StartsWith("https://library-operations-agent.invalid/problems/", StringComparison.Ordinal));
        Assert.Equal(expectedCode, problem.GetProperty("code").GetString());
        Assert.False(string.IsNullOrWhiteSpace(problem.GetProperty("traceId").GetString()));
    }
}
