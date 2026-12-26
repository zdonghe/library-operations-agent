using System.Text.Json;
using LibraryOps.Application.Abstractions;
using LibraryOps.Application.Contracts;
using LibraryOps.Domain.Entities;
using LibraryOps.Domain.Exceptions;
using LibraryOps.Domain.ValueObjects;
using Microsoft.Extensions.Options;

namespace LibraryOps.Application.Services;

/// <summary>
/// Application use cases for the fine waiver workflow: draft creation, supervisor
/// decisions, and approval-gated exactly-once execution. All state transitions and
/// audit events are written atomically in one unit-of-work save.
/// </summary>
public sealed class FineWaiverService
{
    private static readonly JsonSerializerOptions AuditJsonOptions = new(JsonSerializerDefaults.Web);

    private readonly IFineRepository _fines;
    private readonly IWaiverRepository _waivers;
    private readonly IApprovalRepository _approvals;
    private readonly IWaiverExecutionRepository _executions;
    private readonly IAuditEventRepository _audits;
    private readonly IUnitOfWork _unitOfWork;
    private readonly TimeProvider _timeProvider;
    private readonly IOptions<LibraryOpsOptions> _options;

    public FineWaiverService(
        IFineRepository fines,
        IWaiverRepository waivers,
        IApprovalRepository approvals,
        IWaiverExecutionRepository executions,
        IAuditEventRepository audits,
        IUnitOfWork unitOfWork,
        TimeProvider timeProvider,
        IOptions<LibraryOpsOptions> options)
    {
        _fines = fines;
        _waivers = waivers;
        _approvals = approvals;
        _executions = executions;
        _audits = audits;
        _unitOfWork = unitOfWork;
        _timeProvider = timeProvider;
        _options = options;
    }

    public async Task<WaiverDto> CreateWaiverDraftAsync(CreateWaiverDraftCommand command, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(command);

        var now = _timeProvider.GetUtcNow();
        var correlationId = Correlation.Normalize(command.CorrelationId);
        var actor = WaiverRequest.NormalizeActor(command.Actor);
        var fineId = FineId.From(command.FineId);

        var fine = await _fines.GetAsync(fineId, cancellationToken)
            ?? throw new NotFoundException($"Fine {fineId} was not found.");

        var requestedAmount = Money.Create(command.RequestedAmount);
        if (requestedAmount.Amount <= 0m)
        {
            throw new DomainValidationException("Requested waiver amount must be positive.");
        }

        if (fine.Status is not (FineStatus.Open or FineStatus.PartiallyPaid))
        {
            throw new InvalidStateTransitionException($"Fine {fineId} cannot be waived because its status is {fine.Status}.");
        }

        if (requestedAmount > fine.OutstandingAmount)
        {
            throw new DomainValidationException("Requested waiver amount cannot exceed the outstanding fine balance.");
        }

        // Expire a stale request lazily so an elapsed approval window does not block a new draft.
        var activeWaiver = await _waivers.GetActiveForFineAsync(fineId, cancellationToken);
        if (activeWaiver is not null)
        {
            var activeApproval = await _approvals.GetAsync(activeWaiver.ApprovalId, cancellationToken)
                ?? throw new NotFoundException($"Approval {activeWaiver.ApprovalId} for waiver {activeWaiver.Id} was not found.");

            if (activeApproval.IsExpired(now) &&
                activeApproval.Status is ApprovalStatus.Pending or ApprovalStatus.Approved)
            {
                if (activeApproval.Status == ApprovalStatus.Pending)
                {
                    await ExpirePendingAsync(activeWaiver, activeApproval, now, correlationId, cancellationToken);
                }
                else
                {
                    await ExpireApprovedAsync(activeWaiver, activeApproval, now, correlationId, cancellationToken);
                }
            }
            else if (activeApproval.Status == ApprovalStatus.Expired)
            {
                await EnsureWaiverExpiredAsync(activeWaiver, now, correlationId, cancellationToken);
            }
            else
            {
                throw new InvalidStateTransitionException($"Fine {fineId} already has an active waiver request ({activeWaiver.Id.Value}).");
            }
        }

        var citations = (command.Citations ?? [])
            .Select(c => c is null
                ? throw new DomainValidationException("Policy citations cannot contain null entries.")
                : c.ToPolicyCitation())
            .ToArray();

        var waiverId = WaiverId.New();
        var approvalId = ApprovalId.New();
        var waiver = WaiverRequest.Create(
            waiverId,
            fine.Id,
            fine.LoanId,
            fine.MemberId,
            requestedAmount,
            command.ReasonCode,
            command.Reason,
            citations,
            command.EvidenceJson,
            actor,
            now,
            approvalId);
        var approval = Approval.CreateRequest(approvalId, waiverId, now, now.AddHours(_options.Value.ApprovalTtlHours));

        var events = new[]
        {
            Audit("waiver", waiverId.Value, "waiver.created", actor, correlationId, now, new
            {
                waiverId = waiverId.Value,
                fineId = fine.Id.Value,
                loanId = fine.LoanId.Value,
                requestedAmount = requestedAmount.Amount,
                reasonCode = waiver.ReasonCode,
                citationCount = waiver.Citations.Count,
                status = waiver.Status.ToString(),
            }),
            Audit("approval", approvalId.Value, "approval.requested", actor, correlationId, now, new
            {
                approvalId = approvalId.Value,
                waiverId = waiverId.Value,
                expiresAt = approval.ExpiresAt,
            }),
        };

        await _waivers.AddAsync(waiver, cancellationToken);
        await _approvals.AddAsync(approval, cancellationToken);
        await _audits.AddRangeAsync(events, cancellationToken);

        try
        {
            await _unitOfWork.SaveChangesAsync(cancellationToken);
        }
        catch (DuplicateKeyException ex)
        {
            await _unitOfWork.DiscardChangesAsync(cancellationToken);
            if (ex.ConstraintName?.Contains("UX_Waivers_ActiveFine", StringComparison.OrdinalIgnoreCase) == true)
            {
                throw new InvalidStateTransitionException($"Fine {fineId} already has an active waiver request.");
            }

            throw;
        }

        return waiver.ToDto();
    }

    public async Task<ApprovalDto> ApproveAsync(ApproveWaiverCommand command, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(command);

        var now = _timeProvider.GetUtcNow();
        var correlationId = Correlation.Normalize(command.CorrelationId);
        var actor = WaiverRequest.NormalizeActor(command.Actor);
        var waiverId = WaiverId.From(command.WaiverId);

        var (waiver, approval) = await LoadPairAsync(waiverId, cancellationToken);

        if (approval.Status == ApprovalStatus.Approved)
        {
            if (waiver.Status is WaiverStatus.Approved or WaiverStatus.Executed)
            {
                return approval.ToDto(now);
            }

            throw new InvalidStateTransitionException($"Waiver {waiverId} and approval {approval.Id} are in an inconsistent state.");
        }

        if (approval.Status == ApprovalStatus.Expired)
        {
            await EnsureWaiverExpiredAsync(waiver, now, correlationId, cancellationToken);
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        if (approval.Status != ApprovalStatus.Pending)
        {
            throw new InvalidStateTransitionException($"Approval {approval.Id} is already {approval.Status}.");
        }

        if (waiver.Status != WaiverStatus.PendingApproval)
        {
            throw new InvalidStateTransitionException($"Waiver {waiverId} is {waiver.Status} and cannot be approved.");
        }

        if (approval.IsExpired(now))
        {
            await ExpirePendingAsync(waiver, approval, now, correlationId, cancellationToken);
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        EnsureSeparateApprover(waiver, actor);

        approval.Approve(actor, command.Comment, now);
        waiver.Approve(approval.Id, actor, command.Comment, now);

        var events = new[]
        {
            Audit("approval", approval.Id.Value, "approval.approved", actor, correlationId, now, new
            {
                approvalId = approval.Id.Value,
                waiverId = waiverId.Value,
                decision = "Approved",
                hasComment = !string.IsNullOrEmpty(command.Comment),
            }),
            Audit("waiver", waiverId.Value, "waiver.approved", actor, correlationId, now, new
            {
                waiverId = waiverId.Value,
                status = waiver.Status.ToString(),
            }),
        };
        await _audits.AddRangeAsync(events, cancellationToken);

        try
        {
            await _unitOfWork.SaveChangesAsync(cancellationToken);
        }
        catch (Exception ex) when (ex is DuplicateKeyException or ConcurrencyConflictException)
        {
            await _unitOfWork.DiscardChangesAsync(cancellationToken);
            var (reloadedWaiver, reloadedApproval) = await LoadPairAsync(waiverId, cancellationToken);
            if (reloadedApproval.Status == ApprovalStatus.Approved && reloadedWaiver.Status is WaiverStatus.Approved or WaiverStatus.Executed)
            {
                return reloadedApproval.ToDto(now);
            }

            if (reloadedApproval.Status == ApprovalStatus.Rejected)
            {
                throw new InvalidStateTransitionException($"Approval {reloadedApproval.Id} was already rejected.");
            }

            throw;
        }

        return approval.ToDto(now);
    }

    public async Task<ApprovalDto> RejectAsync(RejectWaiverCommand command, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(command);

        if (string.IsNullOrWhiteSpace(command.Comment))
        {
            throw new DomainValidationException("A rejection comment is required.");
        }

        var now = _timeProvider.GetUtcNow();
        var correlationId = Correlation.Normalize(command.CorrelationId);
        var actor = WaiverRequest.NormalizeActor(command.Actor);
        var waiverId = WaiverId.From(command.WaiverId);

        var (waiver, approval) = await LoadPairAsync(waiverId, cancellationToken);

        if (approval.Status == ApprovalStatus.Rejected)
        {
            if (waiver.Status == WaiverStatus.Rejected)
            {
                return approval.ToDto(now);
            }

            throw new InvalidStateTransitionException($"Waiver {waiverId} and approval {approval.Id} are in an inconsistent state.");
        }

        if (approval.Status == ApprovalStatus.Expired)
        {
            await EnsureWaiverExpiredAsync(waiver, now, correlationId, cancellationToken);
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        if (approval.Status != ApprovalStatus.Pending)
        {
            throw new InvalidStateTransitionException($"Approval {approval.Id} is already {approval.Status}.");
        }

        if (waiver.Status != WaiverStatus.PendingApproval)
        {
            throw new InvalidStateTransitionException($"Waiver {waiverId} is {waiver.Status} and cannot be rejected.");
        }

        if (approval.IsExpired(now))
        {
            await ExpirePendingAsync(waiver, approval, now, correlationId, cancellationToken);
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        EnsureSeparateApprover(waiver, actor);

        approval.Reject(actor, command.Comment, now);
        waiver.Reject(approval.Id, actor, command.Comment, now);

        var events = new[]
        {
            Audit("approval", approval.Id.Value, "approval.rejected", actor, correlationId, now, new
            {
                approvalId = approval.Id.Value,
                waiverId = waiverId.Value,
                decision = "Rejected",
            }),
            Audit("waiver", waiverId.Value, "waiver.rejected", actor, correlationId, now, new
            {
                waiverId = waiverId.Value,
                status = waiver.Status.ToString(),
            }),
        };
        await _audits.AddRangeAsync(events, cancellationToken);

        try
        {
            await _unitOfWork.SaveChangesAsync(cancellationToken);
        }
        catch (Exception ex) when (ex is DuplicateKeyException or ConcurrencyConflictException)
        {
            await _unitOfWork.DiscardChangesAsync(cancellationToken);
            var (reloadedWaiver, reloadedApproval) = await LoadPairAsync(waiverId, cancellationToken);
            if (reloadedApproval.Status == ApprovalStatus.Rejected && reloadedWaiver.Status == WaiverStatus.Rejected)
            {
                return reloadedApproval.ToDto(now);
            }

            if (reloadedApproval.Status == ApprovalStatus.Approved)
            {
                throw new InvalidStateTransitionException($"Approval {reloadedApproval.Id} was already approved.");
            }

            throw;
        }

        return approval.ToDto(now);
    }

    public async Task<ExecutionResultDto> ExecuteAsync(ExecuteWaiverCommand command, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(command);

        var now = _timeProvider.GetUtcNow();
        var correlationId = Correlation.Normalize(command.CorrelationId);
        var actor = WaiverRequest.NormalizeActor(command.Actor);
        var waiverId = WaiverId.From(command.WaiverId);
        var approvalId = ApprovalId.From(command.ApprovalId);

        if (string.IsNullOrWhiteSpace(command.IdempotencyKey))
        {
            throw new DomainValidationException("An idempotency key is required to execute a waiver.");
        }

        var idempotencyKey = command.IdempotencyKey.Trim();
        if (idempotencyKey.Length > 128 || idempotencyKey.Any(char.IsWhiteSpace))
        {
            throw new DomainValidationException("Idempotency key must be at most 128 characters and contain no whitespace.");
        }

        var existingByKey = await _executions.GetByIdempotencyKeyAsync(idempotencyKey, cancellationToken);
        if (existingByKey is not null)
        {
            if (existingByKey.WaiverId != waiverId || existingByKey.ApprovalId != approvalId)
            {
                throw new IdempotencyConflictException("The idempotency key was already used for a different waiver or approval.");
            }

            return await BuildReplayResultAsync(existingByKey, cancellationToken);
        }

        var (waiver, approval) = await LoadPairAsync(waiverId, cancellationToken);

        if (approvalId != waiver.ApprovalId || approvalId != approval.Id || approval.WaiverId != waiver.Id)
        {
            throw new ApprovalRequiredException("The supplied approval record does not match this waiver.");
        }

        var existingByWaiver = await _executions.GetByWaiverAsync(waiverId, cancellationToken);
        if (existingByWaiver is not null)
        {
            if (existingByWaiver.ApprovalId != approvalId)
            {
                throw new ApprovalRequiredException("The waiver was executed under a different approval record.");
            }

            return await BuildReplayResultAsync(existingByWaiver, cancellationToken);
        }

        if (approval.Status == ApprovalStatus.Expired)
        {
            await EnsureWaiverExpiredAsync(waiver, now, correlationId, cancellationToken);
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        if (approval.Status == ApprovalStatus.Pending && approval.IsExpired(now))
        {
            await ExpirePendingAsync(waiver, approval, now, correlationId, cancellationToken);
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        if (approval.Status == ApprovalStatus.Approved && approval.IsExpired(now))
        {
            await ExpireApprovedAsync(waiver, approval, now, correlationId, cancellationToken);
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        if (approval.Status != ApprovalStatus.Approved)
        {
            throw new ApprovalRequiredException($"Waiver {waiverId} cannot be executed: approval {approval.Id} is {approval.Status}.");
        }

        if (waiver.Status != WaiverStatus.Approved)
        {
            throw new ApprovalRequiredException($"Waiver {waiverId} cannot be executed while its status is {waiver.Status}.");
        }

        if (approval.IsExpired(now))
        {
            throw new ApprovalExpiredException($"Approval {approval.Id} expired at {approval.ExpiresAt:O}.");
        }

        var fine = await _fines.GetAsync(waiver.FineId, cancellationToken)
            ?? throw new NotFoundException($"Fine {waiver.FineId} was not found.");

        waiver.MarkExecuted(approval.Id, actor, idempotencyKey, now);
        fine.ApplyWaiver(waiver.RequestedAmount);
        var execution = WaiverExecution.Record(
            ExecutionId.New(),
            waiver.Id,
            approval.Id,
            fine.Id,
            idempotencyKey,
            waiver.RequestedAmount,
            actor,
            now);

        var events = new[]
        {
            Audit("waiver", waiver.Id.Value, "waiver.executed", actor, correlationId, now, new
            {
                waiverId = waiver.Id.Value,
                fineId = fine.Id.Value,
                approvalId = approval.Id.Value,
                amount = execution.Amount.Amount,
                status = waiver.Status.ToString(),
            }),
            Audit("waiver", waiver.Id.Value, "fine.waived", actor, correlationId, now, new
            {
                fineId = fine.Id.Value,
                waiverId = waiver.Id.Value,
                amountWaived = execution.Amount.Amount,
                outstandingAfter = fine.OutstandingAmount.Amount,
                fineStatus = fine.Status.ToString(),
            }),
            Audit("waiver", waiver.Id.Value, "execution.recorded", actor, correlationId, now, new
            {
                executionId = execution.Id.Value,
                waiverId = waiver.Id.Value,
                approvalId = approval.Id.Value,
                amount = execution.Amount.Amount,
            }),
        };

        await _executions.AddAsync(execution, cancellationToken);
        await _audits.AddRangeAsync(events, cancellationToken);

        try
        {
            await _unitOfWork.SaveChangesAsync(cancellationToken);
        }
        catch (Exception ex) when (ex is DuplicateKeyException or ConcurrencyConflictException)
        {
            await _unitOfWork.DiscardChangesAsync(cancellationToken);

            var racedByKey = await _executions.GetByIdempotencyKeyAsync(idempotencyKey, cancellationToken);
            if (racedByKey is not null)
            {
                if (racedByKey.WaiverId != waiverId || racedByKey.ApprovalId != approvalId)
                {
                    throw new IdempotencyConflictException("The idempotency key was already used for a different waiver or approval.");
                }

                return await BuildReplayResultAsync(racedByKey, cancellationToken);
            }

            var racedByWaiver = await _executions.GetByWaiverAsync(waiverId, cancellationToken);
            if (racedByWaiver is not null)
            {
                return await BuildReplayResultAsync(racedByWaiver, cancellationToken);
            }

            // A concurrent rejection, approval, or expiry may have won the race.
            var (reloadedWaiver, reloadedApproval) = await LoadPairAsync(waiverId, cancellationToken);
            if (reloadedApproval.Status == ApprovalStatus.Expired ||
                (reloadedApproval.Status is ApprovalStatus.Pending or ApprovalStatus.Approved && reloadedApproval.IsExpired(now)))
            {
                throw new ApprovalExpiredException($"Approval {reloadedApproval.Id} expired at {reloadedApproval.ExpiresAt:O}.");
            }

            if (reloadedApproval.Status != ApprovalStatus.Approved || reloadedWaiver.Status != WaiverStatus.Approved)
            {
                throw new ApprovalRequiredException($"Waiver {waiverId} cannot be executed: it is {reloadedWaiver.Status} and approval {reloadedApproval.Id} is {reloadedApproval.Status}.");
            }

            throw;
        }

        return new ExecutionResultDto(
            execution.Id.Value,
            waiver.Id.Value,
            approval.Id.Value,
            waiver.Status.ToString(),
            execution.Amount.Amount,
            fine.OutstandingAmount.Amount,
            fine.Status.ToString(),
            Replayed: false,
            execution.ExecutedBy,
            execution.ExecutedAt);
    }

    private async Task<ExecutionResultDto> BuildReplayResultAsync(WaiverExecution execution, CancellationToken cancellationToken)
    {
        var fine = await _fines.GetAsync(execution.FineId, cancellationToken)
            ?? throw new NotFoundException($"Fine {execution.FineId} was not found.");

        return new ExecutionResultDto(
            execution.Id.Value,
            execution.WaiverId.Value,
            execution.ApprovalId.Value,
            WaiverStatus.Executed.ToString(),
            execution.Amount.Amount,
            fine.OutstandingAmount.Amount,
            fine.Status.ToString(),
            Replayed: true,
            execution.ExecutedBy,
            execution.ExecutedAt);
    }

    private async Task<(WaiverRequest Waiver, Approval Approval)> LoadPairAsync(WaiverId waiverId, CancellationToken cancellationToken)
    {
        var waiver = await _waivers.GetAsync(waiverId, cancellationToken)
            ?? throw new NotFoundException($"Waiver {waiverId} was not found.");
        var approval = await _approvals.GetAsync(waiver.ApprovalId, cancellationToken)
            ?? throw new NotFoundException($"Approval {waiver.ApprovalId} for waiver {waiverId} was not found.");
        return (waiver, approval);
    }

    private async Task ExpirePendingAsync(
        WaiverRequest waiver,
        Approval approval,
        DateTimeOffset now,
        string correlationId,
        CancellationToken cancellationToken)
    {
        approval.Expire(now);
        waiver.Expire(approval.Id, now);
        await _audits.AddRangeAsync(
            [
                Audit("approval", approval.Id.Value, "approval.expired", "system:expiry", correlationId, now, new
                {
                    approvalId = approval.Id.Value,
                    waiverId = waiver.Id.Value,
                    expiresAt = approval.ExpiresAt,
                }),
                Audit("waiver", waiver.Id.Value, "waiver.expired", "system:expiry", correlationId, now, new
                {
                    waiverId = waiver.Id.Value,
                    status = waiver.Status.ToString(),
                }),
            ],
            cancellationToken);
        await _unitOfWork.SaveChangesAsync(cancellationToken);
    }

    private async Task ExpireApprovedAsync(
        WaiverRequest waiver,
        Approval approval,
        DateTimeOffset now,
        string correlationId,
        CancellationToken cancellationToken)
    {
        approval.ExpireApproved(now);
        waiver.ExpireApproved(approval.Id, now);
        await _audits.AddRangeAsync(
            [
                Audit("approval", approval.Id.Value, "approval.expired", "system:expiry", correlationId, now, new
                {
                    approvalId = approval.Id.Value,
                    waiverId = waiver.Id.Value,
                    expiresAt = approval.ExpiresAt,
                    previousStatus = "Approved",
                }),
                Audit("waiver", waiver.Id.Value, "waiver.expired", "system:expiry", correlationId, now, new
                {
                    waiverId = waiver.Id.Value,
                    status = waiver.Status.ToString(),
                    previousStatus = "Approved",
                }),
            ],
            cancellationToken);
        await _unitOfWork.SaveChangesAsync(cancellationToken);
    }

    private async Task EnsureWaiverExpiredAsync(
        WaiverRequest waiver,
        DateTimeOffset now,
        string correlationId,
        CancellationToken cancellationToken)
    {
        if (waiver.Status == WaiverStatus.PendingApproval)
        {
            waiver.Expire(waiver.ApprovalId, now);
        }
        else if (waiver.Status == WaiverStatus.Approved)
        {
            waiver.ExpireApproved(waiver.ApprovalId, now);
        }
        else
        {
            return;
        }

        await _audits.AddRangeAsync(
            [
                Audit("waiver", waiver.Id.Value, "waiver.expired", "system:expiry", correlationId, now, new
                {
                    waiverId = waiver.Id.Value,
                    status = waiver.Status.ToString(),
                }),
            ],
            cancellationToken);
        await _unitOfWork.SaveChangesAsync(cancellationToken);
    }

    private static void EnsureSeparateApprover(WaiverRequest waiver, string actor)
    {
        if (string.Equals(waiver.CreatedBy, actor, StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidStateTransitionException(
                "The requester who created a waiver request cannot approve or reject the same request. A different supervisor must decide it.");
        }
    }

    private static AuditEvent Audit(
        string aggregateType,
        string aggregateId,
        string eventType,
        string actor,
        string correlationId,
        DateTimeOffset at,
        object payload) =>
        AuditEvent.Create(
            aggregateType,
            aggregateId,
            eventType,
            actor,
            correlationId,
            at,
            JsonSerializer.Serialize(payload, AuditJsonOptions));
}
