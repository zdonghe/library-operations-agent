import type { components } from './schema';

export type ApprovalOutcome = components['schemas']['ApprovalOutcome'];
export type ExecutionView = components['schemas']['ExecutionView'];
export type RunView = components['schemas']['RunView'];
export type HealthResponse = components['schemas']['HealthResponse'];
export type DemoRole = 'staff' | 'supervisor';

export interface CitationView {
  document_id: string;
  section: string;
  title?: string | null;
  section_title?: string | null;
  effective_date: string;
  citation_reference: string;
}

export interface WorkflowEvent {
  event: string;
  run_id: string;
  sequence: number;
  occurred_at?: string;
  data: Record<string, unknown>;
}

export interface MetaResponse {
  mode: string;
  model_label: string;
  safety_provider: string;
  policy_answer_source: string;
  as_of_date: string;
  demo_identity_notice: string;
}

export interface ApprovalRecord {
  approvalId: string;
  waiverId: string;
  status: string;
  createdAt: string;
  expiresAt: string;
  decidedBy?: string | null;
  decidedAt?: string | null;
  comment?: string | null;
}

export interface WaiverRecord {
  waiverId: string;
  fineId: string;
  loanId: string;
  memberId: string;
  requestedAmount: number;
  currency: string;
  reasonCode: string;
  reason: string;
  citations: Array<{ documentId: string; section: string; effectiveDate: string }>;
  evidenceJson: string;
  status: string;
  approvalId: string;
  createdBy: string;
  createdAt: string;
}

export interface FineRecord {
  fineId: string;
  loanId: string;
  memberId: string;
  amount: number;
  outstandingAmount: number;
  currency: string;
  assessedOn: string;
  status: string;
  reasonCode: string;
}

export interface LoanRecord {
  loanId: string;
  memberId: string;
  itemId: string;
  checkedOutOn: string;
  dueOn: string;
  returnedOn?: string | null;
  status: string;
}

export interface PendingApprovalItem {
  approval: ApprovalRecord;
  waiver: WaiverRecord;
  fine: FineRecord;
  loan: LoanRecord;
}

export interface ProblemDetail {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  code?: string;
}
