using LibraryOps.Application.Contracts;
using LibraryOps.Application.Services;
using LibraryOps.Domain.Exceptions;
using LibraryOps.Infrastructure.Persistence;
using LibraryOps.IntegrationTests.Support;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;

namespace LibraryOps.IntegrationTests;

[Collection(IntegrationCollection.Name)]
public sealed class WaiverWorkflowServiceTests
{
    private static readonly DateTimeOffset T0 = new(2026, 12, 26, 12, 0, 0, TimeSpan.Zero);
    private readonly IntegrationEnvironment _env;

    public WaiverWorkflowServiceTests(IntegrationEnvironment environment) => _env = environment;

    private static CreateWaiverDraftCommand DraftCommand(
        string fineId,
        decimal amount,
        string actor = "staff-1",
        string correlationId = "corr-test-1") =>
        new(
            fineId,
            amount,
            "LIBRARY_CLOSED",
            "Library was closed on the assessment date.",
            [new CitationInput("FIN-WAIVER-2026", "4.2", new DateOnly(2026, 1, 15))],
            "{\"source\":\"unit-test\",\"fineId\":\"F-1042\"}",
            actor,
            correlationId);

    private static async Task<WaiverDto> CreateDraftAsync(IServiceProvider provider, CreateWaiverDraftCommand command)
    {
        await using var scope = provider.CreateAsyncScope();
        return await scope.ServiceProvider.GetRequiredService<FineWaiverService>().CreateWaiverDraftAsync(command, CancellationToken.None);
    }

    private static async Task<ApprovalDto> ApproveAsync(IServiceProvider provider, string waiverId, string actor = "sup-1", string? comment = "Verified against policy 4.2.")
    {
        await using var scope = provider.CreateAsyncScope();
        return await scope.ServiceProvider.GetRequiredService<FineWaiverService>().ApproveAsync(
            new ApproveWaiverCommand(waiverId, actor, comment, "corr-approve"), CancellationToken.None);
    }

    private static async Task<ApprovalDto> RejectAsync(IServiceProvider provider, string waiverId, string actor = "sup-1", string comment = "Closed-day exception does not apply.")
    {
        await using var scope = provider.CreateAsyncScope();
        return await scope.ServiceProvider.GetRequiredService<FineWaiverService>().RejectAsync(
            new RejectWaiverCommand(waiverId, actor, comment, "corr-reject"), CancellationToken.None);
    }

    private static async Task<ExecutionResultDto> ExecuteAsync(IServiceProvider provider, string waiverId, string approvalId, string idempotencyKey, string actor = "agent-worker")
    {
        await using var scope = provider.CreateAsyncScope();
        return await scope.ServiceProvider.GetRequiredService<FineWaiverService>().ExecuteAsync(
            new ExecuteWaiverCommand(waiverId, approvalId, idempotencyKey, actor, "corr-execute"), CancellationToken.None);
    }

    private static async Task<WaiverDto> GetWaiverAsync(IServiceProvider provider, string waiverId)
    {
        await using var scope = provider.CreateAsyncScope();
        return await scope.ServiceProvider.GetRequiredService<LibraryQueryService>().GetWaiverAsync(waiverId, CancellationToken.None);
    }

    private static async Task<FineDto> GetFineAsync(IServiceProvider provider, string fineId)
    {
        await using var scope = provider.CreateAsyncScope();
        return await scope.ServiceProvider.GetRequiredService<LibraryQueryService>().GetFineAsync(fineId, CancellationToken.None);
    }

    private static async Task<IReadOnlyList<AuditEventDto>> GetAuditAsync(IServiceProvider provider, string waiverId)
    {
        await using var scope = provider.CreateAsyncScope();
        return await scope.ServiceProvider.GetRequiredService<LibraryQueryService>().GetAuditTrailAsync(waiverId, CancellationToken.None);
    }

    [Fact]
    public async Task Draft_creates_pending_waiver_and_approval_without_changing_fine_balance()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));

        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12.00m));

        Assert.StartsWith("W-", waiver.WaiverId, StringComparison.Ordinal);
        Assert.StartsWith("A-", waiver.ApprovalId, StringComparison.Ordinal);
        Assert.Equal("PendingApproval", waiver.Status);
        Assert.Equal(12.00m, waiver.RequestedAmount);
        Assert.Single(waiver.Citations);
        Assert.Equal("FIN-WAIVER-2026#4.2", waiver.Citations[0].Reference);
        Assert.Equal("staff-1", waiver.CreatedBy);

        var fine = await GetFineAsync(provider, "F-1042");
        Assert.Equal(12.00m, fine.OutstandingAmount);
        Assert.Equal("Open", fine.Status);

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            var approval = await db.Approvals.SingleAsync(a => a.WaiverId == Domain.ValueObjects.WaiverId.From(waiver.WaiverId));
            Assert.Equal("Pending", approval.Status.ToString());
            Assert.Equal(T0.AddHours(72), approval.ExpiresAt);
            Assert.Equal(T0, approval.CreatedAt);
        }

        var audit = await GetAuditAsync(provider, waiver.WaiverId);
        Assert.Equal(["waiver.created", "approval.requested"], audit.Select(a => a.EventType).ToArray());
        Assert.All(audit, a => Assert.Equal("staff-1", a.Actor));
        Assert.All(audit, a => Assert.Equal("corr-test-1", a.CorrelationId));
    }

    [Fact]
    public async Task Draft_rejects_unknown_fine_bad_amount_inactive_fine_and_duplicate_active_request()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));

        await Assert.ThrowsAsync<NotFoundException>(() => CreateDraftAsync(provider, DraftCommand("F-9999", 5m)));
        await Assert.ThrowsAsync<DomainValidationException>(() => CreateDraftAsync(provider, DraftCommand("F-1042", 0m)));
        await Assert.ThrowsAsync<DomainValidationException>(() => CreateDraftAsync(provider, DraftCommand("F-1042", 12.01m)));
        await Assert.ThrowsAsync<InvalidStateTransitionException>(() => CreateDraftAsync(provider, DraftCommand("F-1108", 1m))); // Paid
        await Assert.ThrowsAsync<InvalidStateTransitionException>(() => CreateDraftAsync(provider, DraftCommand("F-1109", 1m))); // Waived
        await Assert.ThrowsAsync<DomainValidationException>(() => CreateDraftAsync(provider, DraftCommand("F-1042", 12m) with { Citations = [] }));
        await Assert.ThrowsAsync<DomainValidationException>(() => CreateDraftAsync(provider, DraftCommand("F-1042", 12m) with { EvidenceJson = "[1,2,3]" }));

        var first = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));
        var ex = await Assert.ThrowsAsync<InvalidStateTransitionException>(() => CreateDraftAsync(provider, DraftCommand("F-1042", 11m)));
        Assert.Contains(first.WaiverId, ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Approval_is_idempotent_for_duplicate_requests_and_creates_one_audit_event_set()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));

        var first = await ApproveAsync(provider, waiver.WaiverId, "sup-1");
        var second = await ApproveAsync(provider, waiver.WaiverId, "sup-2", null);

        Assert.Equal("Approved", first.Status);
        Assert.Equal("Approved", second.Status);
        Assert.Equal("sup-1", second.DecidedBy);
        Assert.Equal(first.DecidedAt, second.DecidedAt);

        var w = await GetWaiverAsync(provider, waiver.WaiverId);
        Assert.Equal("Approved", w.Status);
        Assert.Equal("sup-1", w.DecidedBy);

        var audit = await GetAuditAsync(provider, waiver.WaiverId);
        Assert.Equal(1, audit.Count(a => a.EventType == "approval.approved"));
        Assert.Equal(1, audit.Count(a => a.EventType == "waiver.approved"));
        Assert.Equal(12.00m, (await GetFineAsync(provider, "F-1042")).OutstandingAmount);
    }

    [Fact]
    public async Task Rejection_requires_comment_is_terminal_and_frees_fine_for_new_draft()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));

        await Assert.ThrowsAsync<DomainValidationException>(() => RejectAsync(provider, waiver.WaiverId, comment: "   "));
        var rejection = await RejectAsync(provider, waiver.WaiverId, "sup-1", "No closure exception applies.");
        Assert.Equal("Rejected", rejection.Status);
        Assert.Equal("No closure exception applies.", rejection.Comment);

        var duplicateReject = await RejectAsync(provider, waiver.WaiverId, "sup-2", "again");
        Assert.Equal("sup-1", duplicateReject.DecidedBy);
        await Assert.ThrowsAsync<InvalidStateTransitionException>(() => ApproveAsync(provider, waiver.WaiverId));

        await Assert.ThrowsAsync<ApprovalRequiredException>(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "key-after-reject"));
        var fine = await GetFineAsync(provider, "F-1042");
        Assert.Equal(12.00m, fine.OutstandingAmount);
        Assert.Equal("Open", fine.Status);

        var audit = await GetAuditAsync(provider, waiver.WaiverId);
        Assert.Equal(1, audit.Count(a => a.EventType == "approval.rejected"));
        Assert.Equal(1, audit.Count(a => a.EventType == "waiver.rejected"));
        Assert.DoesNotContain(audit, a => a.EventType.StartsWith("execution", StringComparison.Ordinal));

        var next = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m, correlationId: "corr-test-2"));
        Assert.NotEqual(waiver.WaiverId, next.WaiverId);
        Assert.Equal("PendingApproval", next.Status);
    }

    [Fact]
    public async Task Execution_happy_path_changes_fine_once_and_writes_complete_audit_trail()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));
        await ApproveAsync(provider, waiver.WaiverId);

        var result = await ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "waiver-key-001");

        Assert.False(result.Replayed);
        Assert.Equal("Executed", result.WaiverStatus);
        Assert.Equal(12.00m, result.AmountWaived);
        Assert.Equal(0m, result.RemainingOutstanding);
        Assert.Equal("Waived", result.FineStatus);
        Assert.Equal("agent-worker", result.ExecutedBy);
        Assert.StartsWith("E-", result.ExecutionId, StringComparison.Ordinal);

        var fine = await GetFineAsync(provider, "F-1042");
        Assert.Equal(0m, fine.OutstandingAmount);
        Assert.Equal("Waived", fine.Status);

        var w = await GetWaiverAsync(provider, waiver.WaiverId);
        Assert.Equal("Executed", w.Status);
        Assert.Equal(T0, w.ExecutedAt);

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            Assert.Equal(1, await db.WaiverExecutions.CountAsync(e => e.WaiverId == Domain.ValueObjects.WaiverId.From(waiver.WaiverId)));
        }

        var audit = await GetAuditAsync(provider, waiver.WaiverId);
        Assert.Equal(
            ["waiver.created", "approval.requested", "approval.approved", "waiver.approved", "waiver.executed", "fine.waived", "execution.recorded"],
            audit.Select(a => a.EventType).ToArray());
        Assert.Equal(audit.OrderBy(a => a.Id).Select(a => a.Id), audit.Select(a => a.Id));
        Assert.Equal("agent-worker", audit.Single(a => a.EventType == "waiver.executed").Actor);
    }

    [Fact]
    public async Task Partial_waiver_leaves_fine_partially_paid()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 5.00m));
        await ApproveAsync(provider, waiver.WaiverId);

        var result = await ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "partial-key-001");

        Assert.Equal(5.00m, result.AmountWaived);
        Assert.Equal(7.00m, result.RemainingOutstanding);
        Assert.Equal("PartiallyPaid", result.FineStatus);
        var fine = await GetFineAsync(provider, "F-1042");
        Assert.Equal(7.00m, fine.OutstandingAmount);
        Assert.Equal("PartiallyPaid", fine.Status);
    }

    [Fact]
    public async Task Execution_retries_never_execute_twice_and_same_key_for_other_waiver_conflicts()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));
        await ApproveAsync(provider, waiver.WaiverId);
        var first = await ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "idem-key-1");
        var auditCount = (await GetAuditAsync(provider, waiver.WaiverId)).Count;

        var sameKey = await ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "idem-key-1");
        var differentKey = await ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "idem-key-2");
        var differentActor = await ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "idem-key-1", "agent-worker-2");

        Assert.True(sameKey.Replayed);
        Assert.True(differentKey.Replayed);
        Assert.True(differentActor.Replayed);
        Assert.Equal(first.ExecutionId, sameKey.ExecutionId);
        Assert.Equal(first.ExecutionId, differentKey.ExecutionId);
        Assert.Equal(first.ExecutionId, differentActor.ExecutionId);
        Assert.Equal(first.ExecutedAt, sameKey.ExecutedAt);
        Assert.Equal(first.ExecutedBy, sameKey.ExecutedBy);
        Assert.Equal(0m, (await GetFineAsync(provider, "F-1042")).OutstandingAmount);
        Assert.Equal(auditCount, (await GetAuditAsync(provider, waiver.WaiverId)).Count);

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            Assert.Equal(1, await db.WaiverExecutions.CountAsync());
            Assert.Equal(1, await db.AuditEvents.CountAsync(e => e.EventType == "waiver.executed"));
        }

        var otherWaiver = await CreateDraftAsync(provider, DraftCommand("F-1115", 8.50m));
        await ApproveAsync(provider, otherWaiver.WaiverId);
        await Assert.ThrowsAsync<IdempotencyConflictException>(() =>
            ExecuteAsync(provider, otherWaiver.WaiverId, otherWaiver.ApprovalId, "idem-key-1"));
        Assert.Equal(8.50m, (await GetFineAsync(provider, "F-1115")).OutstandingAmount);
    }

    [Fact]
    public async Task Execution_requires_matching_approved_unexpired_approval_and_key()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        var time = new ManualTimeProvider(T0);
        await using var provider = database.BuildProvider(time);
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));

        // Pending approval, mismatched approval id, and missing key are all rejected with no write.
        await Assert.ThrowsAsync<ApprovalRequiredException>(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "key-pending"));
        await Assert.ThrowsAsync<ApprovalRequiredException>(() => ExecuteAsync(provider, waiver.WaiverId, "A-WRONG00000", "key-wrong-approval"));
        await Assert.ThrowsAsync<DomainValidationException>(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, " "));
        await Assert.ThrowsAsync<DomainValidationException>(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "has space"));
        Assert.Equal(12.00m, (await GetFineAsync(provider, "F-1042")).OutstandingAmount);

        var approval = await ApproveAsync(provider, waiver.WaiverId);
        Assert.Equal("Approved", approval.Status);

        // Move past the 72h approval window.
        time.Advance(TimeSpan.FromHours(72).Add(TimeSpan.FromSeconds(1)));
        var expired = await Assert.ThrowsAsync<ApprovalExpiredException>(() =>
            ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "key-expired"));
        Assert.Contains("expired", expired.Message, StringComparison.OrdinalIgnoreCase);

        Assert.Equal(12.00m, (await GetFineAsync(provider, "F-1042")).OutstandingAmount);
        var expiredWaiver = await GetWaiverAsync(provider, waiver.WaiverId);
        Assert.Equal("Expired", expiredWaiver.Status);

        await using (var scope = provider.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
            Assert.Equal(0, await db.WaiverExecutions.CountAsync());
            var storedApproval = await db.Approvals.SingleAsync(a => a.WaiverId == Domain.ValueObjects.WaiverId.From(waiver.WaiverId));
            Assert.Equal("Expired", storedApproval.Status.ToString());
            Assert.Equal(1, await db.AuditEvents.CountAsync(e => e.EventType == "approval.expired"));
            Assert.Equal(1, await db.AuditEvents.CountAsync(e => e.EventType == "waiver.expired"));
        }

        // An expired approval cannot be approved later.
        await Assert.ThrowsAsync<ApprovalExpiredException>(() => ApproveAsync(provider, waiver.WaiverId));

        // Expiry frees the fine for a new draft.
        var next = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m, correlationId: "corr-after-expiry"));
        Assert.NotEqual(waiver.WaiverId, next.WaiverId);
    }

    [Fact]
    public async Task Pending_approval_expires_on_decision_attempt_and_returns_409_style_error()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        var time = new ManualTimeProvider(T0);
        await using var provider = database.BuildProvider(time);
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1112", 22m));

        time.Advance(TimeSpan.FromHours(72).Add(TimeSpan.FromMinutes(1)));
        await Assert.ThrowsAsync<ApprovalExpiredException>(() => ApproveAsync(provider, waiver.WaiverId));
        await Assert.ThrowsAsync<ApprovalExpiredException>(() => RejectAsync(provider, waiver.WaiverId));

        await using var scope = provider.CreateAsyncScope();
        var pending = await scope.ServiceProvider.GetRequiredService<LibraryQueryService>().GetPendingApprovalsAsync(CancellationToken.None);
        Assert.Empty(pending);
    }

    [Fact]
    public async Task Concurrent_approvals_result_in_one_decision_and_one_audit_pair()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));

        var results = await Task.WhenAll(
            Task.Run(() => ApproveAsync(provider, waiver.WaiverId, "sup-1")),
            Task.Run(() => ApproveAsync(provider, waiver.WaiverId, "sup-2")));

        Assert.All(results, r => Assert.Equal("Approved", r.Status));
        Assert.Single(results.Select(r => r.DecidedBy).Distinct());
        var audit = await GetAuditAsync(provider, waiver.WaiverId);
        Assert.Equal(1, audit.Count(a => a.EventType == "approval.approved"));
        Assert.Equal(1, audit.Count(a => a.EventType == "waiver.approved"));
    }

    [Fact]
    public async Task Concurrent_executions_with_same_key_execute_exactly_once()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));
        await ApproveAsync(provider, waiver.WaiverId);

        var results = await Task.WhenAll(
            Task.Run(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "concurrent-key")),
            Task.Run(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "concurrent-key")));

        Assert.Single(results.Select(r => r.ExecutionId).Distinct());
        Assert.Equal(1, results.Count(r => !r.Replayed));
        Assert.Equal(0m, (await GetFineAsync(provider, "F-1042")).OutstandingAmount);

        await using var scope = provider.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
        Assert.Equal(1, await db.WaiverExecutions.CountAsync());
        Assert.Equal(1, await db.AuditEvents.CountAsync(e => e.EventType == "waiver.executed"));
        Assert.Equal(1, await db.AuditEvents.CountAsync(e => e.EventType == "fine.waived"));
        Assert.Equal(1, await db.AuditEvents.CountAsync(e => e.EventType == "execution.recorded"));
    }

    [Fact]
    public async Task Concurrent_executions_with_different_keys_execute_exactly_once()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));
        await ApproveAsync(provider, waiver.WaiverId);

        var results = await Task.WhenAll(
            Task.Run(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "concurrent-key-a")),
            Task.Run(() => ExecuteAsync(provider, waiver.WaiverId, waiver.ApprovalId, "concurrent-key-b")));

        Assert.Single(results.Select(r => r.ExecutionId).Distinct());
        Assert.Equal(1, results.Count(r => !r.Replayed));
        await using var scope = provider.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<LibraryOpsDbContext>();
        Assert.Equal(1, await db.WaiverExecutions.CountAsync());
        Assert.Equal(1, await db.AuditEvents.CountAsync(e => e.EventType == "waiver.executed"));
    }

    [Fact]
    public async Task Requester_cannot_approve_or_reject_own_request()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m, actor: "sup-1"));

        await Assert.ThrowsAsync<InvalidStateTransitionException>(() => ApproveAsync(provider, waiver.WaiverId, "sup-1"));
        await Assert.ThrowsAsync<InvalidStateTransitionException>(() => ApproveAsync(provider, waiver.WaiverId, " SUP-1 "));
        await Assert.ThrowsAsync<InvalidStateTransitionException>(() => RejectAsync(provider, waiver.WaiverId, "sup-1"));

        var stillPending = await GetWaiverAsync(provider, waiver.WaiverId);
        Assert.Equal("PendingApproval", stillPending.Status);

        var approved = await ApproveAsync(provider, waiver.WaiverId, "sup-2");
        Assert.Equal("Approved", approved.Status);
        Assert.Equal("sup-2", approved.DecidedBy);
        Assert.Equal(12.00m, (await GetFineAsync(provider, "F-1042")).OutstandingAmount);
    }

    [Fact]
    public async Task Pending_approval_listing_contains_draft_with_fine_and_loan_details()
    {
        await using var database = await TestDatabase.CreateAsync(_env.SqlConnectionString);
        await using var provider = database.BuildProvider(new ManualTimeProvider(T0));
        var waiver = await CreateDraftAsync(provider, DraftCommand("F-1042", 12m));

        await using var scope = provider.CreateAsyncScope();
        var queries = scope.ServiceProvider.GetRequiredService<LibraryQueryService>();
        var pending = await queries.GetPendingApprovalsAsync(CancellationToken.None);

        var item = Assert.Single(pending);
        Assert.Equal(waiver.ApprovalId, item.Approval.ApprovalId);
        Assert.Equal("Pending", item.Approval.Status);
        Assert.Equal(waiver.WaiverId, item.Waiver.WaiverId);
        Assert.Equal("F-1042", item.Fine.FineId);
        Assert.Equal("L-2042", item.Loan.LoanId);
        Assert.Equal("M-1002", item.Waiver.MemberId);

        var detail = await queries.GetApprovalAsync(waiver.ApprovalId, CancellationToken.None);
        Assert.Equal(item.Waiver.WaiverId, detail.Waiver.WaiverId);
    }
}
