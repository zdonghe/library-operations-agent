import { useCallback, useEffect, useState } from 'react';
import type { RefObject } from 'react';
import { ApiProblem, approveWaiver, fetchApprovals, fetchWaiverRun, rejectWaiver } from '../api/client';
import type { ApprovalOutcome, DemoRole, PendingApprovalItem, RunView, WorkflowEvent } from '../api/types';
import { displayValue, formatDateTime, formatMoney } from '../format';
import { EventTimeline } from './EventTimeline';

interface ApprovalQueueProps {
  role: DemoRole;
  refreshToken: number;
  headingRef: RefObject<HTMLHeadingElement | null>;
}

function errorMessage(caught: unknown): string {
  if (caught instanceof ApiProblem) {
    return caught.detail;
  }
  return 'The request could not be completed. No balance was changed.';
}

function prettifyEvidence(raw: string): string {
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

export function ApprovalQueue({ role, refreshToken, headingRef }: ApprovalQueueProps) {
  const [items, setItems] = useState<PendingApprovalItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [cardErrors, setCardErrors] = useState<Record<string, string | null>>({});
  const [outcomes, setOutcomes] = useState<Record<string, ApprovalOutcome>>({});
  const [busyWaiver, setBusyWaiver] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [runDetails, setRunDetails] = useState<Record<string, RunView | null>>({});
  const [detailErrors, setDetailErrors] = useState<Record<string, string | null>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const pending = await fetchApprovals(role);
      setItems(pending);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [role]);

  useEffect(() => {
    void load();
  }, [load, refreshToken]);

  async function toggleDetails(waiverId: string) {
    if (expanded === waiverId) {
      setExpanded(null);
      return;
    }
    setExpanded(waiverId);
    if (Object.hasOwn(runDetails, waiverId)) {
      return;
    }
    setDetailErrors((previous) => ({ ...previous, [waiverId]: null }));
    try {
      const run = await fetchWaiverRun(waiverId);
      setRunDetails((previous) => ({ ...previous, [waiverId]: run }));
    } catch (caught) {
      setRunDetails((previous) => ({ ...previous, [waiverId]: null }));
      setDetailErrors((previous) => ({ ...previous, [waiverId]: errorMessage(caught) }));
    }
  }

  async function decide(item: PendingApprovalItem, decision: 'approve' | 'reject') {
    const waiverId = item.waiver.waiverId;
    const comment = (comments[waiverId] ?? '').trim();
    if (decision === 'reject' && comment.length === 0) {
      setCardErrors((previous) => ({ ...previous, [waiverId]: 'A rejection comment is required.' }));
      return;
    }
    setBusyWaiver(waiverId);
    setCardErrors((previous) => ({ ...previous, [waiverId]: null }));
    try {
      const outcome =
        decision === 'approve'
          ? await approveWaiver(waiverId, comment.length > 0 ? comment : undefined, role)
          : await rejectWaiver(waiverId, comment, role);
      setOutcomes((previous) => ({ ...previous, [waiverId]: outcome }));
      setComments((previous) => ({ ...previous, [waiverId]: '' }));
      await load();
    } catch (caught) {
      setCardErrors((previous) => ({ ...previous, [waiverId]: errorMessage(caught) }));
      await load();
    } finally {
      setBusyWaiver(null);
    }
  }

  const canDecide = role === 'supervisor';

  return (
    <section aria-labelledby="approval-queue-title" className="panel approval-queue" id="approval-queue">
      <div className="panel-header">
        <h2 id="approval-queue-title" ref={headingRef} tabIndex={-1}>
          Approval queue
        </h2>
        <button type="button" className="secondary" onClick={() => void load()} disabled={loading}>
          {loading ? 'Refreshing…' : 'Refresh queue'}
        </button>
      </div>
      <p className="hint">
        Pending waiver requests with no balance change yet. Only the <strong>Supervisor</strong> demo role can approve or reject.
      </p>

      {error && (
        <div role="alert" className="alert">
          {error}
        </div>
      )}

      {Object.entries(outcomes).map(([waiverId, outcome]) => (
        <div
          key={waiverId}
          role="status"
          className={`outcome ${outcome.status === 'completed' ? 'outcome-success' : outcome.status === 'failed' ? 'alert' : 'outcome-neutral'}`}
        >
          <h3>Decision result for {waiverId}</h3>
          <p>{outcome.message}</p>
          {outcome.execution && (
            <dl className="summary-grid">
              <dt>Fine status</dt>
              <dd>{outcome.execution.fine_status}</dd>
              <dt>Amount waived</dt>
              <dd>{formatMoney(outcome.execution.amount_waived)}</dd>
              <dt>Remaining outstanding</dt>
              <dd>{formatMoney(outcome.execution.remaining_outstanding)}</dd>
              <dt>Execution</dt>
              <dd>{outcome.execution.execution_id}</dd>
              <dt>Replay</dt>
              <dd>{outcome.replayed || outcome.execution.replayed ? 'Yes - prior recorded result returned; no second execution' : 'No'}</dd>
            </dl>
          )}
        </div>
      ))}

      {!loading && items.length === 0 && <p className="empty-state">No pending approvals.</p>}

      <ul className="approval-list">
        {items.map((item) => {
          const waiverId = item.waiver.waiverId;
          const commentId = `comment-${waiverId}`;
          const isBusy = busyWaiver === waiverId;
          const isExpanded = expanded === waiverId;
          const run = runDetails[waiverId];
          const traceEvents = ((run?.events ?? []) as unknown as WorkflowEvent[]).filter((event) =>
            ['plan.created', 'tool.called', 'tool.failed', 'recommendation.ready', 'draft.created', 'approval.required'].includes(
              event.event,
            ),
          );
          return (
            <li key={waiverId} className="approval-card">
              <article aria-labelledby={`approval-title-${waiverId}`}>
                <header className="card-header">
                  <h3 id={`approval-title-${waiverId}`}>
                    Fine {item.fine.fineId}: waive {formatMoney(item.waiver.requestedAmount, item.waiver.currency)}
                  </h3>
                  <span className="badge badge-pending">{item.approval.status}</span>
                </header>

                <dl className="summary-grid">
                  <dt>Fine</dt>
                  <dd>
                    {item.fine.fineId} · {item.fine.status} · outstanding {formatMoney(item.fine.outstandingAmount)} · assessed{' '}
                    {item.fine.assessedOn} · reason {item.fine.reasonCode}
                  </dd>
                  <dt>Loan</dt>
                  <dd>
                    {item.loan.loanId} · due {item.loan.dueOn} · returned {item.loan.returnedOn ?? 'not returned'}
                  </dd>
                  <dt>Member</dt>
                  <dd>{item.waiver.memberId} (synthetic)</dd>
                  <dt>Requested</dt>
                  <dd>
                    {formatMoney(item.waiver.requestedAmount, item.waiver.currency)} · code {item.waiver.reasonCode}
                  </dd>
                  <dt>Waiver reason</dt>
                  <dd>{item.waiver.reason}</dd>
                  <dt>Approval expires</dt>
                  <dd>{formatDateTime(item.approval.expiresAt)}</dd>
                </dl>

                <div className="citation-block">
                  <h4>Policy basis</h4>
                  <ul className="citation-list">
                    {item.waiver.citations.map((citation) => (
                      <li key={`${citation.documentId}#${citation.section}`} className="citation-card">
                        <strong>{citation.documentId}</strong> § {citation.section} · effective {citation.effectiveDate}
                      </li>
                    ))}
                  </ul>
                </div>

                <details className="evidence-details">
                  <summary>Evidence snapshot (synthetic)</summary>
                  <pre>{prettifyEvidence(item.waiver.evidenceJson)}</pre>
                </details>

                <div className="decision-area">
                  <label htmlFor={commentId}>Decision comment (required to reject)</label>
                  <textarea
                    id={commentId}
                    rows={2}
                    maxLength={500}
                    value={comments[waiverId] ?? ''}
                    onChange={(event) => setComments((previous) => ({ ...previous, [waiverId]: event.target.value }))}
                    disabled={!canDecide || isBusy}
                    aria-describedby={`${commentId}-hint`}
                  />
                  <p id={`${commentId}-hint`} className="hint">
                    Comments are stored on the approval record; they are not copied into audit payloads.
                  </p>
                  {!canDecide && (
                    <p className="hint role-hint">
                      Only the Supervisor demo role can approve or reject. Switch the demo role above to act on this request.
                    </p>
                  )}
                  {cardErrors[waiverId] && (
                    <p role="alert" className="alert">
                      {cardErrors[waiverId]}
                    </p>
                  )}
                  <div className="button-row">
                    <button type="button" onClick={() => void decide(item, 'approve')} disabled={!canDecide || isBusy}>
                      {isBusy ? 'Submitting…' : 'Approve waiver'}
                    </button>
                    <button
                      type="button"
                      className="danger"
                      onClick={() => void decide(item, 'reject')}
                      disabled={!canDecide || isBusy}
                    >
                      Reject waiver
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      aria-expanded={isExpanded}
                      aria-controls={`detail-${waiverId}`}
                      onClick={() => void toggleDetails(waiverId)}
                    >
                      {isExpanded ? 'Hide details and tool trace' : 'Show details and tool trace'}
                    </button>
                  </div>
                </div>

                {isExpanded && (
                  <section id={`detail-${waiverId}`} aria-label={`Details for waiver ${waiverId}`} className="detail-panel">
                    {detailErrors[waiverId] && (
                      <p role="alert" className="alert">
                        {detailErrors[waiverId]}
                      </p>
                    )}
                    {run && (
                      <>
                        {run.recommendation && (
                          <div>
                            <h4>Recommendation summary</h4>
                            <dl className="summary-grid">
                              <dt>Decision</dt>
                              <dd>{displayValue(run.recommendation.decision)}</dd>
                              <dt>Reason code</dt>
                              <dd>{displayValue(run.recommendation.reason_code)}</dd>
                              <dt>Proposed amount</dt>
                              <dd>{formatMoney(Number(run.recommendation.proposed_amount ?? 0))}</dd>
                              <dt>Rationale</dt>
                              <dd>{displayValue(run.recommendation.rationale)}</dd>
                              <dt>Risk flags</dt>
                              <dd>{displayValue(run.recommendation.risk_flags) || 'none'}</dd>
                              <dt>Missing information</dt>
                              <dd>{displayValue(run.recommendation.missing_information) || 'none'}</dd>
                            </dl>
                          </div>
                        )}
                        <EventTimeline
                          events={traceEvents}
                          idPrefix={`queue-${waiverId}`}
                          heading="Sanitized tool trace and planning steps"
                          emptyText="No stored trace events for this run."
                        />
                      </>
                    )}
                    {!run && !detailErrors[waiverId] && <p className="hint">Loading stored workflow details…</p>}
                  </section>
                )}
              </article>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
