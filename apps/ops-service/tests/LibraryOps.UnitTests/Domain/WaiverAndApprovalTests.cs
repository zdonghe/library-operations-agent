using LibraryOps.Domain.Entities;
using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;

namespace LibraryOps.UnitTests.Domain;

public sealed class WaiverAndApprovalTests
{
    private static readonly DateTimeOffset Now = new(2026, 12, 25, 12, 0, 0, TimeSpan.Zero);

    private static PolicyCitation Citation() => new("FIN-WAIVER-2026", "4.2", new DateOnly(2026, 1, 15));

    private static WaiverRequest NewWaiver(
        decimal amount = 12m,
        string reasonCode = "LIBRARY_CLOSED",
        string reason = "Library was closed on the assessment date.",
        IReadOnlyList<PolicyCitation>? citations = null,
        string evidence = "{\"fineId\":\"F-1042\"}",
        ApprovalId? approvalId = null) =>
        WaiverRequest.Create(
            WaiverId.From("W-0000000001"),
            FineId.From("F-1042"),
            LoanId.From("L-2042"),
            MemberId.From("M-1002"),
            Money.Create(amount),
            reasonCode,
            reason,
            citations ?? [Citation()],
            evidence,
            "staff-1",
            Now,
            approvalId ?? ApprovalId.From("A-0000000001"));

    private static Approval NewApproval() =>
        Approval.CreateRequest(ApprovalId.From("A-0000000001"), WaiverId.From("W-0000000001"), Now, Now.AddHours(72));

    [Fact]
    public void Draft_requires_positive_amount_reason_evidence_and_citations()
    {
        Assert.Throws<DomainValidationException>(() => NewWaiver(amount: 0m));
        Assert.Throws<DomainValidationException>(() => NewWaiver(reasonCode: "lowercase"));
        Assert.Throws<DomainValidationException>(() => NewWaiver(reasonCode: ""));
        Assert.Throws<DomainValidationException>(() => NewWaiver(reason: " "));
        Assert.Throws<DomainValidationException>(() => NewWaiver(citations: []));
        Assert.Throws<DomainValidationException>(() => NewWaiver(citations: [Citation(), Citation(), Citation(), Citation(), Citation(), Citation(), Citation(), Citation(), Citation(), Citation(), Citation()]));
        Assert.Throws<DomainValidationException>(() => NewWaiver(evidence: "not json"));
        Assert.Throws<DomainValidationException>(() => NewWaiver(evidence: "[1,2]"));
        Assert.Throws<DomainValidationException>(() => NewWaiver(evidence: ""));
    }

    [Fact]
    public void Draft_starts_pending_with_normalized_fields()
    {
        var waiver = NewWaiver(reasonCode: " LIBRARY_CLOSED ", reason: "  Closed day.  ");

        Assert.Equal(WaiverStatus.PendingApproval, waiver.Status);
        Assert.Equal("LIBRARY_CLOSED", waiver.ReasonCode);
        Assert.Equal("Closed day.", waiver.Reason);
        Assert.Equal("staff-1", waiver.CreatedBy);
        Assert.Single(waiver.Citations);
        Assert.Equal("A-0000000001", waiver.ApprovalId.Value);
    }

    [Fact]
    public void Approval_and_rejection_only_work_from_pending_with_matching_approval()
    {
        var waiver = NewWaiver();

        Assert.Throws<ApprovalRequiredException>(() => waiver.Approve(ApprovalId.From("A-OTHER"), "sup-1", null, Now));
        Assert.Throws<ApprovalRequiredException>(() => waiver.Reject(ApprovalId.From("A-OTHER"), "sup-1", "no", Now));
        Assert.Throws<DomainValidationException>(() => waiver.Reject(ApprovalId.From("A-0000000001"), "sup-1", "  ", Now));

        waiver.Approve(ApprovalId.From("A-0000000001"), "sup-1", "Looks good", Now.AddMinutes(5));
        Assert.Equal(WaiverStatus.Approved, waiver.Status);
        Assert.Equal("sup-1", waiver.DecidedBy);
        Assert.Equal("Looks good", waiver.DecisionNote);

        Assert.Throws<InvalidStateTransitionException>(() => waiver.Approve(ApprovalId.From("A-0000000001"), "sup-2", null, Now.AddMinutes(6)));
        Assert.Throws<InvalidStateTransitionException>(() => waiver.Reject(ApprovalId.From("A-0000000001"), "sup-2", "no", Now.AddMinutes(6)));
    }

    [Fact]
    public void Rejected_waiver_is_terminal_and_cannot_be_executed()
    {
        var waiver = NewWaiver();
        waiver.Reject(ApprovalId.From("A-0000000001"), "sup-1", "Policy does not apply.", Now.AddMinutes(5));

        Assert.Equal(WaiverStatus.Rejected, waiver.Status);
        Assert.Throws<ApprovalRequiredException>(() => waiver.MarkExecuted(ApprovalId.From("A-0000000001"), "worker-1", "key-1", Now.AddMinutes(6)));
        Assert.Throws<InvalidStateTransitionException>(() => waiver.Reject(ApprovalId.From("A-0000000001"), "sup-1", "again", Now.AddMinutes(6)));
    }

    [Fact]
    public void Execution_requires_approved_status_matching_approval_and_idempotency_key()
    {
        var waiver = NewWaiver();

        Assert.Throws<ApprovalRequiredException>(() => waiver.MarkExecuted(ApprovalId.From("A-0000000001"), "worker-1", "key-1", Now));
        waiver.Approve(ApprovalId.From("A-0000000001"), "sup-1", null, Now.AddMinutes(1));
        Assert.Throws<ApprovalRequiredException>(() => waiver.MarkExecuted(ApprovalId.From("A-OTHER"), "worker-1", "key-1", Now.AddMinutes(2)));
        Assert.Throws<DomainValidationException>(() => waiver.MarkExecuted(ApprovalId.From("A-0000000001"), "worker-1", "  ", Now.AddMinutes(2)));
        Assert.Throws<DomainValidationException>(() => waiver.MarkExecuted(ApprovalId.From("A-0000000001"), "worker-1", "has space", Now.AddMinutes(2)));

        waiver.MarkExecuted(ApprovalId.From("A-0000000001"), "worker-1", "key-1", Now.AddMinutes(2));
        Assert.Equal(WaiverStatus.Executed, waiver.Status);
        Assert.Equal("worker-1", waiver.ExecutedBy);
        Assert.Equal("key-1", waiver.ExecutionIdempotencyKey);
        Assert.Throws<InvalidStateTransitionException>(() => waiver.MarkExecuted(ApprovalId.From("A-0000000001"), "worker-1", "key-2", Now.AddMinutes(3)));
    }

    [Fact]
    public void Expired_waiver_blocks_decisions_and_execution()
    {
        var waiver = NewWaiver();
        waiver.Expire(ApprovalId.From("A-0000000001"), Now.AddHours(72).AddMinutes(1));

        Assert.Equal(WaiverStatus.Expired, waiver.Status);
        Assert.Equal("system:expiry", waiver.DecidedBy);
        Assert.Throws<InvalidStateTransitionException>(() => waiver.Approve(ApprovalId.From("A-0000000001"), "sup-1", null, Now.AddHours(73)));
        Assert.Throws<ApprovalRequiredException>(() => waiver.MarkExecuted(ApprovalId.From("A-0000000001"), "worker-1", "key-1", Now.AddHours(73)));
    }

    [Fact]
    public void Approval_validates_window_decisions_and_expiry()
    {
        Assert.Throws<DomainValidationException>(() => Approval.CreateRequest(ApprovalId.From("A-1"), WaiverId.From("W-1"), Now, Now));
        Assert.Throws<DomainValidationException>(() => Approval.CreateRequest(ApprovalId.From("A-1"), WaiverId.From("W-1"), Now, Now.AddMinutes(-1)));

        var pending = NewApproval();
        Assert.False(pending.IsExpired(Now.AddHours(72)));
        Assert.True(pending.IsExpired(Now.AddHours(72).AddSeconds(1)));
        Assert.Throws<ApprovalExpiredException>(() => pending.Approve("sup-1", null, Now.AddHours(72).AddSeconds(1)));
        Assert.Throws<InvalidStateTransitionException>(() => pending.Expire(Now.AddHours(1)));

        var approved = NewApproval();
        approved.Approve(" sup-1 ", "  ok  ", Now.AddMinutes(5));
        Assert.Equal(ApprovalStatus.Approved, approved.Status);
        Assert.Equal("sup-1", approved.DecidedBy);
        Assert.Equal("ok", approved.Comment);
        Assert.Throws<InvalidStateTransitionException>(() => approved.Reject("sup-2", "no", Now.AddMinutes(10)));
        Assert.Throws<InvalidStateTransitionException>(() => approved.Expire(Now.AddDays(10)));

        var rejected = NewApproval();
        Assert.Throws<DomainValidationException>(() => rejected.Reject("sup-1", " ", Now.AddMinutes(5)));
        rejected.Reject("sup-1", "Policy 4.2 not met.", Now.AddMinutes(5));
        Assert.Equal(ApprovalStatus.Rejected, rejected.Status);
        Assert.Throws<InvalidStateTransitionException>(() => rejected.Approve("sup-2", null, Now.AddMinutes(6)));

        var expiring = NewApproval();
        expiring.Expire(Now.AddHours(73));
        Assert.Equal(ApprovalStatus.Expired, expiring.Status);
        Assert.Throws<InvalidStateTransitionException>(() => expiring.Approve("sup-1", null, Now.AddHours(74)));
    }

    [Fact]
    public void AuditEvent_validates_fields_and_payload()
    {
        var auditEvent = AuditEvent.Create("waiver", "W-0000000001", "waiver.created", "staff-1", "corr-1", Now, "{\"waiverId\":\"W-0000000001\"}");
        Assert.Equal("waiver.created", auditEvent.EventType);

        Assert.Throws<DomainValidationException>(() => AuditEvent.Create("", "W-1", "waiver.created", "a", "c", Now, "{}"));
        Assert.Throws<DomainValidationException>(() => AuditEvent.Create("waiver", "W-1", "Waiver.Created", "a", "c", Now, "{}"));
        Assert.Throws<DomainValidationException>(() => AuditEvent.Create("waiver", "W-1", "waiver.created", " ", "c", Now, "{}"));
        Assert.Throws<DomainValidationException>(() => AuditEvent.Create("waiver", "W-1", "waiver.created", "a", " ", Now, "{}"));
        Assert.Throws<DomainValidationException>(() => AuditEvent.Create("waiver", "W-1", "waiver.created", "a", "c", Now, "not-json"));
    }

    [Fact]
    public void WaiverExecution_validates_inputs()
    {
        var execution = WaiverExecution.Record(
            ExecutionId.From("E-0000000001"), WaiverId.From("W-1"), ApprovalId.From("A-1"), FineId.From("F-1"),
            " key-1 ", Money.Create(12m), " worker-1 ", Now);
        Assert.Equal("key-1", execution.IdempotencyKey);
        Assert.Equal("worker-1", execution.ExecutedBy);

        Assert.Throws<DomainValidationException>(() => WaiverExecution.Record(
            ExecutionId.From("E-1"), WaiverId.From("W-1"), ApprovalId.From("A-1"), FineId.From("F-1"),
            "key", Money.Create(0m), "worker", Now));
        Assert.Throws<DomainValidationException>(() => WaiverExecution.Record(
            ExecutionId.From("E-1"), WaiverId.From("W-1"), ApprovalId.From("A-1"), FineId.From("F-1"),
            "bad key", Money.Create(1m), "worker", Now));
        Assert.Throws<DomainValidationException>(() => WaiverExecution.Record(
            ExecutionId.From("E-1"), WaiverId.From("W-1"), ApprovalId.From("A-1"), FineId.From("F-1"),
            " ", Money.Create(1m), "worker", Now));
    }
}
