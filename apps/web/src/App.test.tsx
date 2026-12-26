import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from './App';
import { ApiProblem } from './api/client';
import type { ApprovalOutcome, MetaResponse, PendingApprovalItem, RunView, WorkflowEvent } from './api/types';

const mocks = vi.hoisted(() => ({
  streamRun: vi.fn(),
  fetchMeta: vi.fn(),
  fetchApprovals: vi.fn(),
  fetchWaiverRun: vi.fn(),
  approveWaiver: vi.fn(),
  rejectWaiver: vi.fn(),
}));

vi.mock('./api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api/client')>();
  return {
    ...actual,
    streamRun: mocks.streamRun,
    fetchMeta: mocks.fetchMeta,
    fetchApprovals: mocks.fetchApprovals,
    fetchWaiverRun: mocks.fetchWaiverRun,
    approveWaiver: mocks.approveWaiver,
    rejectWaiver: mocks.rejectWaiver,
  };
});

const META: MetaResponse = {
  mode: 'offline',
  model_label: 'offline-scripted-emulator (not Foundry, not an LLM)',
  safety_provider: 'offline-heuristic-emulator (not Azure AI Content Safety)',
  policy_answer_source: 'offline-extractive-stub (not Foundry Agent Service)',
  as_of_date: '2026-12-25',
  demo_identity_notice: 'Role selection is simulated demo identity, not authentication.',
};

const CITATION = {
  document_id: 'FIN-WAIVER-2026',
  section: '4.2',
  title: 'Fine Waiver and Appeals Policy',
  section_title: 'Closed-day and service-disruption fines',
  effective_date: '2026-01-15',
  citation_reference: 'FIN-WAIVER-2026#4.2',
};

function wireEvents(events: Array<{ event: string; data: Record<string, unknown> }>): WorkflowEvent[] {
  return events.map((item, index) => ({
    event: item.event,
    run_id: 'run-test',
    sequence: index + 1,
    occurred_at: '2026-12-26T05:00:00+00:00',
    data: item.data,
  }));
}

function makeStream(events: WorkflowEvent[]) {
  return async (
    _message: string,
    _role: string,
    onEvent: (event: WorkflowEvent) => void,
    _signal?: AbortSignal,
  ): Promise<void> => {
    for (const event of events) {
      onEvent(event);
    }
  };
}

const PENDING_ITEM: PendingApprovalItem = {
  approval: {
    approvalId: 'A-TEST000001',
    waiverId: 'W-TEST000001',
    status: 'Pending',
    createdAt: '2026-12-26T05:00:00+00:00',
    expiresAt: '2026-12-29T05:00:00+00:00',
    decidedBy: null,
    decidedAt: null,
    comment: null,
  },
  waiver: {
    waiverId: 'W-TEST000001',
    fineId: 'F-1042',
    loanId: 'L-2042',
    memberId: 'M-1002',
    requestedAmount: 12,
    currency: 'CAD',
    reasonCode: 'LIBRARY_CLOSED',
    reason: 'The overdue fine was assessed on an official library closure day.',
    citations: [{ documentId: 'FIN-WAIVER-2026', section: '4.2', effectiveDate: '2026-01-15' }],
    evidenceJson: '{"fine":{"fineId":"F-1042","outstandingAmount":12},"library_hours":{"date":"2026-12-15","isClosed":true}}',
    status: 'PendingApproval',
    approvalId: 'A-TEST000001',
    createdBy: 'agent-worker',
    createdAt: '2026-12-26T05:00:00+00:00',
  },
  fine: {
    fineId: 'F-1042',
    loanId: 'L-2042',
    memberId: 'M-1002',
    amount: 12,
    outstandingAmount: 12,
    currency: 'CAD',
    assessedOn: '2026-12-15',
    status: 'Open',
    reasonCode: 'OVERDUE',
  },
  loan: {
    loanId: 'L-2042',
    memberId: 'M-1002',
    itemId: 'I-3042',
    checkedOutOn: '2026-12-01',
    dueOn: '2026-12-15',
    returnedOn: '2026-12-16',
    status: 'Returned',
  },
};

const COMPLETED_OUTCOME: ApprovalOutcome = {
  run_id: 'run-test',
  waiver_id: 'W-TEST000001',
  status: 'completed',
  replayed: false,
  execution: {
    execution_id: 'E-TEST000001',
    waiver_id: 'W-TEST000001',
    approval_id: 'A-TEST000001',
    waiver_status: 'Executed',
    amount_waived: 12,
    remaining_outstanding: 0,
    fine_status: 'Waived',
    replayed: false,
    executed_by: 'agent-worker',
    executed_at: '2026-12-26T05:01:00+00:00',
  },
  message: 'Waiver W-TEST000001 executed and audited.',
  events: [],
};

const REJECTED_OUTCOME: ApprovalOutcome = {
  run_id: 'run-test',
  waiver_id: 'W-TEST000001',
  status: 'rejected',
  replayed: false,
  execution: null,
  message: 'Waiver request rejected; nothing was executed.',
  events: [],
};

const RUN_DETAIL: RunView = {
  run_id: 'run-test',
  status: 'awaiting_approval',
  route: 'fine_waiver',
  message: 'Can we waive fine F-1042?',
  fine_id: 'F-1042',
  waiver_id: 'W-TEST000001',
  approval_id: 'A-TEST000001',
  recommendation: {
    eligible: true,
    decision: 'recommend_waiver',
    reason_code: 'LIBRARY_CLOSED',
    proposed_amount: 12,
    rationale: 'Fine F-1042 was assessed on an official closure day.',
    risk_flags: ['routine_waiver'],
    missing_information: [],
  },
  citations: [CITATION],
  execution: null,
  error: null,
  answer: null,
  answer_source: null,
  events: [],
  created_at: '2026-12-26T05:00:00+00:00',
  updated_at: '2026-12-26T05:00:00+00:00',
};

function setupDefaultMocks() {
  mocks.fetchMeta.mockResolvedValue(META);
  mocks.fetchApprovals.mockResolvedValue([]);
  mocks.fetchWaiverRun.mockResolvedValue(RUN_DETAIL);
}

describe('App', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setupDefaultMocks();
  });

  it('shows the simulated identity banner, runtime labels, and role switch', async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(screen.getByRole('heading', { level: 1, name: /Library Operations Agent/i })).toBeInTheDocument();
    expect(screen.getByText(/simulated for this proof-of-concept and is not authentication/i)).toBeInTheDocument();
    expect(await screen.findByText(/Mode: offline/)).toBeInTheDocument();
    expect(screen.getByText(/Safety: offline-heuristic-emulator/)).toBeInTheDocument();
    expect(screen.getByText(/Policy answers: offline-extractive-stub/)).toBeInTheDocument();

    const staff = screen.getByRole('radio', { name: 'Staff' });
    const supervisor = screen.getByRole('radio', { name: 'Supervisor' });
    expect(staff).toBeChecked();
    expect(supervisor).not.toBeChecked();
    await user.click(supervisor);
    expect(supervisor).toBeChecked();
  });

  it('streams a policy answer, renders it as text (never HTML), and shows validated citations', async () => {
    const user = userEvent.setup();
    const events = wireEvents([
      { event: 'run.started', data: { mode: 'offline', model_label: META.model_label } },
      { event: 'route.selected', data: { route: 'policy_question', reason: 'rules question', confidence: 0.85 } },
      { event: 'tool.called', data: { tool: 'search_policies', stage: 'policy_read', ok: true, latency_ms: 4.2 } },
      {
        event: 'citation.validated',
        data: { count: 1, citations: [CITATION], validator: 'committed-current-corpus' },
      },
      {
        event: 'run.completed',
        data: {
          status: 'answered',
          answer: 'Closure-day fines must be waived. <img src=x onerror=alert(1)>',
          answer_source: META.policy_answer_source,
          citations: [CITATION],
          tools_used: [{ tool: 'search_policies', stage: 'policy_read' }],
          safety_degraded: false,
          degraded: false,
        },
      },
    ]);
    mocks.streamRun.mockImplementation(makeStream(events));

    const { container } = render(<App />);
    await user.type(screen.getByLabelText('Question or fine review request'), 'When must a closure-day fine be waived?');
    await user.click(screen.getByRole('button', { name: 'Run assistant' }));

    expect(await screen.findByRole('heading', { name: 'Answer' })).toBeInTheDocument();
    const answer = screen.getByText(/Closure-day fines must be waived/);
    expect(answer.textContent).toContain('<img src=x onerror=alert(1)>');
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText(/Answer source: offline-extractive-stub/)).toBeInTheDocument();
    expect(screen.getByText('FIN-WAIVER-2026')).toBeInTheDocument();
    expect(screen.getByText(/§ 4.2/)).toBeInTheDocument();
    expect(screen.getByText(/Effective 2026-01-15/)).toBeInTheDocument();
    expect(screen.getByText(/Run finished with status: answered/)).toBeInTheDocument();

    const call = mocks.streamRun.mock.calls[0] as [string, string, unknown, AbortSignal];
    expect(call[0]).toBe('When must a closure-day fine be waived?');
    expect(call[1]).toBe('staff');
    expect(call[3]).toBeInstanceOf(AbortSignal);
  });

  it('pauses at approval, keeps staff read-only, and lets a supervisor approve once', async () => {
    const user = userEvent.setup();
    let pending: PendingApprovalItem[] = [PENDING_ITEM];
    mocks.fetchApprovals.mockImplementation(async () => pending);
    mocks.approveWaiver.mockImplementation(async () => {
      pending = [];
      return COMPLETED_OUTCOME;
    });
    const events = wireEvents([
      { event: 'run.started', data: { mode: 'offline' } },
      { event: 'route.selected', data: { route: 'fine_waiver', reason: 'specific fine', confidence: 0.95 } },
      { event: 'plan.created', data: { fine_id: 'F-1042', evidence_tools: ['get_fine'], notes: 'plan' } },
      { event: 'tool.called', data: { tool: 'get_fine', stage: 'waiver_read', ok: true, latency_ms: 3.1 } },
      {
        event: 'recommendation.ready',
        data: {
          eligible: true,
          decision: 'recommend_waiver',
          reason_code: 'LIBRARY_CLOSED',
          proposed_amount: 12,
          citations: [CITATION],
          risk_flags: ['routine_waiver'],
          rationale: 'Assessed on a closure day.',
        },
      },
      {
        event: 'draft.created',
        data: { waiver_id: 'W-TEST000001', approval_id: 'A-TEST000001', fine_id: 'F-1042', requested_amount: 12, status: 'PendingApproval', draft_only: true, balance_changed: false },
      },
      {
        event: 'approval.required',
        data: {
          waiver_id: 'W-TEST000001',
          approval_id: 'A-TEST000001',
          fine_id: 'F-1042',
          requested_amount: 12,
          message: 'Supervisor approval is required before execution. The fine balance has not changed.',
          citations: [CITATION],
        },
      },
    ]);
    mocks.streamRun.mockImplementation(makeStream(events));

    render(<App />);
    await user.click(screen.getByRole('button', { name: 'Closed-day fine F-1042' }));
    await user.click(screen.getByRole('button', { name: 'Run assistant' }));

    expect(await screen.findByRole('heading', { name: 'Supervisor approval required' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: /Fine F-1042: waive/ })).toBeInTheDocument();
    expect(screen.getAllByText(/W-TEST000001/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/12\.00/).length).toBeGreaterThan(0);

    const approveButton = screen.getByRole('button', { name: 'Approve waiver' });
    const rejectButton = screen.getByRole('button', { name: 'Reject waiver' });
    expect(approveButton).toBeDisabled();
    expect(rejectButton).toBeDisabled();
    expect(screen.getAllByText(/Only the Supervisor demo role can approve or reject/).length).toBeGreaterThan(0);

    await user.click(screen.getByRole('radio', { name: 'Supervisor' }));
    expect(approveButton).toBeEnabled();
    await user.type(screen.getByLabelText('Decision comment (required to reject)'), 'Verified closure record.');
    await user.click(approveButton);

    await waitFor(() => expect(mocks.approveWaiver).toHaveBeenCalledWith('W-TEST000001', 'Verified closure record.', 'supervisor'));
    expect(await screen.findByRole('heading', { name: 'Decision result for W-TEST000001' })).toBeInTheDocument();
    expect(screen.getByText(/Waiver W-TEST000001 executed and audited/)).toBeInTheDocument();
    expect(screen.getByText('E-TEST000001')).toBeInTheDocument();
    expect(screen.getByText('Waived')).toBeInTheDocument();
    expect(screen.getByText(/No pending approvals/)).toBeInTheDocument();
  });

  it('requires a rejection comment, surfaces API conflicts, and reports a successful rejection', async () => {
    const user = userEvent.setup();
    let pending: PendingApprovalItem[] = [PENDING_ITEM];
    mocks.fetchApprovals.mockImplementation(async () => pending);
    mocks.rejectWaiver
      .mockRejectedValueOnce(new ApiProblem(409, 'Decision conflict', 'The waiver was already approved by another supervisor.', 'invalid_state_transition'))
      .mockImplementation(async () => {
        pending = [];
        return REJECTED_OUTCOME;
      });

    render(<App />);
    await user.click(screen.getByRole('radio', { name: 'Supervisor' }));
    const rejectButton = await screen.findByRole('button', { name: 'Reject waiver' });

    await user.click(rejectButton);
    expect(await screen.findByText('A rejection comment is required.')).toBeInTheDocument();
    expect(mocks.rejectWaiver).not.toHaveBeenCalled();

    const comment = screen.getByLabelText('Decision comment (required to reject)');
    await user.type(comment, 'Closure exception does not apply.');
    await user.click(rejectButton);
    expect(await screen.findByText(/already approved by another supervisor/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Reject waiver' }));
    await waitFor(() =>
      expect(mocks.rejectWaiver).toHaveBeenCalledWith('W-TEST000001', 'Closure exception does not apply.', 'supervisor'),
    );
    expect(await screen.findByRole('heading', { name: 'Decision result for W-TEST000001' })).toBeInTheDocument();
    expect(screen.getByText(/Waiver request rejected; nothing was executed/)).toBeInTheDocument();
    expect(screen.getByText(/No pending approvals/)).toBeInTheDocument();
  });

  it('shows safe alerts for streaming errors and degraded safety notices', async () => {
    const user = userEvent.setup();
    mocks.streamRun.mockRejectedValueOnce(
      new ApiProblem(503, 'Service unavailable', 'The assistant service is unavailable. No action was taken.', 'dependency_unavailable'),
    );
    render(<App />);
    await user.type(screen.getByLabelText('Question or fine review request'), 'When can a fine be waived?');
    await user.click(screen.getByRole('button', { name: 'Run assistant' }));
    expect(await screen.findByText(/The assistant service is unavailable/)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Answer' })).not.toBeInTheDocument();

    const degradedEvents = wireEvents([
      { event: 'safety.degraded', data: { stage: 'user_input', effect: 'read-only continues degraded' } },
      { event: 'citation.validated', data: { count: 1, citations: [CITATION] } },
      {
        event: 'run.completed',
        data: {
          status: 'answered',
          answer: 'Policy text about closure days.',
          answer_source: META.policy_answer_source,
          citations: [CITATION],
          safety_degraded: true,
          degraded: true,
        },
      },
    ]);
    mocks.streamRun.mockImplementationOnce(makeStream(degradedEvents));
    await user.click(screen.getByRole('button', { name: 'Run assistant' }));
    expect(await screen.findByText(/produced in degraded mode/)).toBeInTheDocument();
    expect(screen.getByText(/Policy text about closure days/)).toBeInTheDocument();
  });

  it('expands approval details with recommendation summary and tool trace', async () => {
    const user = userEvent.setup();
    mocks.fetchApprovals.mockResolvedValue([PENDING_ITEM]);
    const runWithTrace: RunView = {
      ...RUN_DETAIL,
      events: [
        {
          event: 'tool.called',
          run_id: 'run-test',
          sequence: 1,
          data: { tool: 'get_fine', stage: 'waiver_read', ok: true, latency_ms: 3.2 },
        },
      ],
    };
    mocks.fetchWaiverRun.mockResolvedValue(runWithTrace);
    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'Show details and tool trace' }));
    expect(await screen.findByRole('heading', { name: 'Recommendation summary' })).toBeInTheDocument();
    expect(screen.getByText(/Fine F-1042 was assessed on an official closure day/)).toBeInTheDocument();
    expect(screen.getByText(/Sanitized tool trace and planning steps/)).toBeInTheDocument();
    expect(screen.getByText('get_fine')).toBeInTheDocument();
    expect(mocks.fetchWaiverRun).toHaveBeenCalledWith('W-TEST000001');
  });
});
