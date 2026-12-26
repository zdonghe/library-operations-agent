using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;
using LibraryOps.IntegrationTests.Support;

namespace LibraryOps.IntegrationTests;

[Collection(IntegrationCollection.Name)]
public sealed class McpProtocolTests
{
    private static readonly string[] ExpectedTools =
    [
        "create_waiver_draft",
        "execute_waiver",
        "get_audit_trail",
        "get_fine",
        "get_library_hours",
        "get_loan",
        "get_member_summary",
        "get_waiver_status",
    ];

    private readonly IntegrationEnvironment _env;

    public McpProtocolTests(IntegrationEnvironment environment) => _env = environment;

    private async Task<McpClient> ConnectAsync()
    {
        var transport = new HttpClientTransport(new HttpClientTransportOptions
        {
            Endpoint = new Uri($"{_env.BaseUrl}/mcp"),
            TransportMode = HttpTransportMode.StreamableHttp,
            ConnectionTimeout = TimeSpan.FromSeconds(30),
        });
        return await McpClient.CreateAsync(transport);
    }

    private static async Task<JsonElement> ContentJsonAsync(CallToolResult result)
    {
        if (result.StructuredContent is { } structured)
        {
            return structured.Clone();
        }

        var text = result.Content.OfType<TextContentBlock>().FirstOrDefault()?.Text
            ?? throw new InvalidOperationException("Tool result had no text or structured content.");
        return JsonDocument.Parse(text).RootElement.Clone();
    }

    private static string ContentText(CallToolResult result) =>
        string.Join("\n", result.Content.OfType<TextContentBlock>().Select(t => t.Text));

    [Fact]
    public async Task ListTools_exposes_allowlisted_tools_with_annotations_and_schemas()
    {
        await using var client = await ConnectAsync();
        var tools = await client.ListToolsAsync();

        Assert.Equal(ExpectedTools, tools.Select(t => t.Name).OrderBy(n => n, StringComparer.Ordinal).ToArray());
        Assert.DoesNotContain(tools, t => new[] { "shell", "sql", "exec", "read_file", "http_get" }.Contains(t.Name, StringComparer.OrdinalIgnoreCase));

        var fine = tools.Single(t => t.Name == "get_fine");
        Assert.True(fine.ProtocolTool.Annotations?.ReadOnlyHint);
        Assert.Contains("fine_id", fine.JsonSchema.GetProperty("properties").EnumerateObject().Select(p => p.Name));

        var draft = tools.Single(t => t.Name == "create_waiver_draft");
        Assert.False(draft.ProtocolTool.Annotations?.ReadOnlyHint);
        Assert.False(draft.ProtocolTool.Annotations?.DestructiveHint);
        var draftProps = draft.JsonSchema.GetProperty("properties").EnumerateObject().Select(p => p.Name).ToArray();
        Assert.Contains("fine_id", draftProps);
        Assert.Contains("requested_amount", draftProps);
        Assert.Contains("reason_code", draftProps);
        Assert.Contains("reason", draftProps);
        Assert.Contains("citations", draftProps);
        Assert.Contains("evidence_json", draftProps);
        Assert.DoesNotContain("actor", draftProps);

        var execute = tools.Single(t => t.Name == "execute_waiver");
        Assert.True(execute.ProtocolTool.Annotations?.DestructiveHint);
        Assert.True(execute.ProtocolTool.Annotations?.IdempotentHint);
        Assert.False(execute.ProtocolTool.Annotations?.ReadOnlyHint);
        var executeSchema = execute.JsonSchema;
        var executeProps = executeSchema.GetProperty("properties").EnumerateObject().Select(p => p.Name).ToArray();
        Assert.Equal(["approval_id", "idempotency_key", "waiver_id"], executeProps.OrderBy(p => p, StringComparer.Ordinal).ToArray());
        var required = executeSchema.GetProperty("required").EnumerateArray().Select(e => e.GetString()).ToArray();
        Assert.Equal(executeProps.OrderBy(p => p, StringComparer.Ordinal), required.OrderBy(p => p, StringComparer.Ordinal));
    }

    [Fact]
    public async Task Read_only_tools_return_data_and_invalid_inputs_are_tool_errors()
    {
        await using var client = await ConnectAsync();

        var fineResult = await client.CallToolAsync("get_fine", new Dictionary<string, object?> { ["fine_id"] = "F-1122" });
        Assert.False(fineResult.IsError ?? false);
        var fine = await ContentJsonAsync(fineResult);
        Assert.Equal("F-1122", fine.GetProperty("fineId").GetString());
        Assert.Equal(13.25m, fine.GetProperty("outstandingAmount").GetDecimal());
        Assert.Equal("Open", fine.GetProperty("status").GetString());

        var loan = await ContentJsonAsync(await client.CallToolAsync("get_loan", new Dictionary<string, object?> { ["loan_id"] = "L-2042" }));
        Assert.Equal("2026-12-15", loan.GetProperty("dueOn").GetString());
        Assert.Equal("Returned", loan.GetProperty("status").GetString());

        var member = await ContentJsonAsync(await client.CallToolAsync("get_member_summary", new Dictionary<string, object?> { ["member_id"] = "M-1002" }));
        Assert.Contains("synthetic", member.GetProperty("displayName").GetString(), StringComparison.OrdinalIgnoreCase);
        Assert.Equal("Active", member.GetProperty("membershipStatus").GetString());

        var hours = await ContentJsonAsync(await client.CallToolAsync("get_library_hours", new Dictionary<string, object?> { ["date"] = "2026-12-15" }));
        Assert.True(hours.GetProperty("isClosed").GetBoolean());
        Assert.Contains("synthetic", hours.GetProperty("closureReason").GetString(), StringComparison.OrdinalIgnoreCase);

        var missing = await client.CallToolAsync("get_fine", new Dictionary<string, object?> { ["fine_id"] = "F-9999" });
        Assert.True(missing.IsError);
        Assert.Contains("not found", ContentText(missing), StringComparison.OrdinalIgnoreCase);

        var invalidId = await client.CallToolAsync("get_fine", new Dictionary<string, object?> { ["fine_id"] = "bad id!" });
        Assert.True(invalidId.IsError);
        Assert.Contains("must be", ContentText(invalidId), StringComparison.OrdinalIgnoreCase);

        var badDate = await client.CallToolAsync("get_library_hours", new Dictionary<string, object?> { ["date"] = "12/15/2026" });
        Assert.True(badDate.IsError);
        Assert.Contains("YYYY-MM-DD", ContentText(badDate), StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public async Task Unapproved_waiver_cannot_execute_via_mcp_and_approval_enables_exactly_once_execution()
    {
        await using var client = await ConnectAsync();
        var draftArgs = new Dictionary<string, object?>
        {
            ["fine_id"] = "F-1115",
            ["requested_amount"] = 8.50m,
            ["reason_code"] = "LIBRARY_CLOSED",
            ["reason"] = "Library was closed on the assessment date.",
            ["citations"] = new[]
            {
                new Dictionary<string, object?>
                {
                    ["documentId"] = "FIN-WAIVER-2026",
                    ["section"] = "4.2",
                    ["effectiveDate"] = "2026-01-15",
                },
            },
            ["evidence_json"] = "{\"fineId\":\"F-1115\",\"libraryClosed\":false}",
        };

        var draftResult = await client.CallToolAsync("create_waiver_draft", draftArgs);
        Assert.False(draftResult.IsError ?? false);
        var waiver = await ContentJsonAsync(draftResult);
        var waiverId = waiver.GetProperty("waiverId").GetString()!;
        var approvalId = waiver.GetProperty("approvalId").GetString()!;
        Assert.Equal("PendingApproval", waiver.GetProperty("status").GetString());

        var pendingFine = await ContentJsonAsync(await client.CallToolAsync("get_fine", new Dictionary<string, object?> { ["fine_id"] = "F-1115" }));
        Assert.Equal(8.50m, pendingFine.GetProperty("outstandingAmount").GetDecimal());

        var executeArgs = new Dictionary<string, object?>
        {
            ["waiver_id"] = waiverId,
            ["approval_id"] = approvalId,
            ["idempotency_key"] = "mcp-idem-001",
        };
        var unapproved = await client.CallToolAsync("execute_waiver", executeArgs);
        Assert.True(unapproved.IsError);
        Assert.Contains("approval", ContentText(unapproved), StringComparison.OrdinalIgnoreCase);
        var fineStillOpen = await ContentJsonAsync(await client.CallToolAsync("get_fine", new Dictionary<string, object?> { ["fine_id"] = "F-1115" }));
        Assert.Equal(8.50m, fineStillOpen.GetProperty("outstandingAmount").GetDecimal());
        Assert.Equal("Open", fineStillOpen.GetProperty("status").GetString());

        // Wrong approval id must also be rejected, even if the real approval is approved below.
        using (var http = new HttpClient { BaseAddress = new Uri(_env.BaseUrl) })
        {
            http.DefaultRequestHeaders.Add("X-Actor", "sup-1");
            http.DefaultRequestHeaders.Add("X-Correlation-Id", "corr-mcp-approve");
            using var body = new StringContent($"{{\"comment\":\"Verified against policy 4.2.\"}}", System.Text.Encoding.UTF8, "application/json");
            using var approve = await http.PostAsync($"/api/waivers/{waiverId}/approve", body);
            Assert.True(approve.IsSuccessStatusCode, await approve.Content.ReadAsStringAsync());
        }

        var wrongApproval = await client.CallToolAsync("execute_waiver", new Dictionary<string, object?>
        {
            ["waiver_id"] = waiverId,
            ["approval_id"] = "A-WRONG00000",
            ["idempotency_key"] = "mcp-idem-wrong",
        });
        Assert.True(wrongApproval.IsError);
        Assert.Contains("approval", ContentText(wrongApproval), StringComparison.OrdinalIgnoreCase);

        var executed = await client.CallToolAsync("execute_waiver", executeArgs);
        Assert.False(executed.IsError ?? false);
        var result = await ContentJsonAsync(executed);
        var executionId = result.GetProperty("executionId").GetString()!;
        Assert.StartsWith("E-", executionId, StringComparison.Ordinal);
        Assert.False(result.GetProperty("replayed").GetBoolean());
        Assert.Equal(8.50m, result.GetProperty("amountWaived").GetDecimal());
        Assert.Equal(0m, result.GetProperty("remainingOutstanding").GetDecimal());
        Assert.Equal("Waived", result.GetProperty("fineStatus").GetString());

        var replay = await ContentJsonAsync(await client.CallToolAsync("execute_waiver", executeArgs));
        Assert.True(replay.GetProperty("replayed").GetBoolean());
        Assert.Equal(executionId, replay.GetProperty("executionId").GetString());

        var fineAfter = await ContentJsonAsync(await client.CallToolAsync("get_fine", new Dictionary<string, object?> { ["fine_id"] = "F-1115" }));
        Assert.Equal(0m, fineAfter.GetProperty("outstandingAmount").GetDecimal());
        Assert.Equal("Waived", fineAfter.GetProperty("status").GetString());

        var status = await ContentJsonAsync(await client.CallToolAsync("get_waiver_status", new Dictionary<string, object?> { ["waiver_id"] = waiverId }));
        Assert.Equal("Executed", status.GetProperty("status").GetString());

        var audit = await ContentJsonAsync(await client.CallToolAsync("get_audit_trail", new Dictionary<string, object?> { ["waiver_id"] = waiverId }));
        var eventTypes = audit.EnumerateArray().Select(e => e.GetProperty("eventType").GetString()!).ToArray();
        Assert.Equal(
            ["waiver.created", "approval.requested", "approval.approved", "waiver.approved", "waiver.executed", "fine.waived", "execution.recorded"],
            eventTypes);
        Assert.Equal(1, eventTypes.Count(e => e == "waiver.executed"));
    }

    [Fact]
    public async Task Invalid_tool_arguments_are_rejected_without_side_effects_and_unknown_tools_fail_protocol()
    {
        await using var client = await ConnectAsync();

        var emptyCitations = await client.CallToolAsync("create_waiver_draft", new Dictionary<string, object?>
        {
            ["fine_id"] = "F-1101",
            ["requested_amount"] = 5m,
            ["reason_code"] = "LIBRARY_CLOSED",
            ["reason"] = "test",
            ["citations"] = Array.Empty<object>(),
            ["evidence_json"] = "{}",
        });
        Assert.True(emptyCitations.IsError);
        Assert.Contains("citation", ContentText(emptyCitations), StringComparison.OrdinalIgnoreCase);

        var tooLarge = await client.CallToolAsync("create_waiver_draft", new Dictionary<string, object?>
        {
            ["fine_id"] = "F-1101",
            ["requested_amount"] = 18.76m,
            ["reason_code"] = "LIBRARY_CLOSED",
            ["reason"] = "test",
            ["citations"] = new[]
            {
                new Dictionary<string, object?> { ["documentId"] = "FIN-WAIVER-2026", ["section"] = "4.2", ["effectiveDate"] = "2026-01-15" },
            },
            ["evidence_json"] = "{}",
        });
        Assert.True(tooLarge.IsError);
        Assert.Contains("outstanding", ContentText(tooLarge), StringComparison.OrdinalIgnoreCase);

        var validDraft = await ContentJsonAsync(await client.CallToolAsync("create_waiver_draft", new Dictionary<string, object?>
        {
            ["fine_id"] = "F-1101",
            ["requested_amount"] = 18.75m,
            ["reason_code"] = "LIBRARY_CLOSED",
            ["reason"] = "test",
            ["citations"] = new[]
            {
                new Dictionary<string, object?> { ["documentId"] = "FIN-WAIVER-2026", ["section"] = "4.2", ["effectiveDate"] = "2026-01-15" },
            },
            ["evidence_json"] = "{}",
        }));
        var waiverId = validDraft.GetProperty("waiverId").GetString()!;
        var approvalId = validDraft.GetProperty("approvalId").GetString()!;

        var blankKey = await client.CallToolAsync("execute_waiver", new Dictionary<string, object?>
        {
            ["waiver_id"] = waiverId,
            ["approval_id"] = approvalId,
            ["idempotency_key"] = "   ",
        });
        Assert.True(blankKey.IsError);
        Assert.Contains("idempotency", ContentText(blankKey), StringComparison.OrdinalIgnoreCase);

        await Assert.ThrowsAnyAsync<Exception>(async () =>
            await client.CallToolAsync("shell", new Dictionary<string, object?> { ["cmd"] = "whoami" }));

        var fine = await ContentJsonAsync(await client.CallToolAsync("get_fine", new Dictionary<string, object?> { ["fine_id"] = "F-1101" }));
        Assert.Equal(18.75m, fine.GetProperty("outstandingAmount").GetDecimal());
        Assert.Equal("Open", fine.GetProperty("status").GetString());
    }
}
