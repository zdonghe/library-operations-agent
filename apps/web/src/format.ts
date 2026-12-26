import type { CitationView, WorkflowEvent } from './api/types';

export function formatMoney(amount: number, currency = 'CAD'): string {
  try {
    return new Intl.NumberFormat('en-CA', { style: 'currency', currency, minimumFractionDigits: 2 }).format(amount);
  } catch {
    return `${amount.toFixed(2)} ${currency}`;
  }
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return 'n/a';
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString('en-CA', { dateStyle: 'medium', timeStyle: 'short' });
}

export function eventLabel(eventName: string): string {
  const labels: Record<string, string> = {
    'run.started': 'Run started',
    'safety.screened': 'Safety screened',
    'safety.blocked': 'Safety blocked',
    'safety.degraded': 'Safety degraded',
    'route.selected': 'Route selected',
    'plan.created': 'Evidence plan',
    'tool.called': 'Tool called',
    'tool.failed': 'Tool failed',
    'citation.validated': 'Citations validated',
    'citation.invalid': 'Invalid citations',
    'recommendation.ready': 'Recommendation',
    'draft.created': 'Draft created',
    'approval.required': 'Approval required',
    'approval.received': 'Approval decision received',
    'execution.completed': 'Execution completed',
    'run.completed': 'Run completed',
    'run.failed': 'Run failed',
  };
  return labels[eventName] ?? eventName;
}

function truncate(value: string, limit = 220): string {
  return value.length > limit ? `${value.slice(0, limit)}…` : value;
}

function scalar(value: unknown): string | undefined {
  if (typeof value === 'string') {
    return truncate(value);
  }
  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  if (Array.isArray(value)) {
    return truncate(value.map((item) => scalar(item) ?? '').filter(Boolean).join(', '));
  }
  if (value && typeof value === 'object') {
    return truncate(JSON.stringify(value));
  }
  return undefined;
}

export function summarizeEventData(event: WorkflowEvent): Array<[string, string]> {
  const data = event.data;
  const fieldsByEvent: Record<string, string[]> = {
    'run.started': ['mode', 'model_label', 'safety_provider', 'role'],
    'safety.screened': ['stage', 'allowed', 'provider', 'categories'],
    'safety.blocked': ['stage', 'provider', 'reason', 'categories'],
    'safety.degraded': ['stage', 'effect'],
    'route.selected': ['route', 'reason', 'confidence', 'by'],
    'plan.created': ['fine_id', 'evidence_tools', 'notes'],
    'tool.called': ['tool', 'stage', 'ok', 'latency_ms', 'arguments'],
    'tool.failed': ['tool', 'stage', 'error', 'latency_ms'],
    'citation.validated': ['count', 'validator'],
    'citation.invalid': ['citations'],
    'recommendation.ready': ['decision', 'eligible', 'reason_code', 'proposed_amount', 'risk_flags', 'missing_information', 'rationale'],
    'draft.created': ['waiver_id', 'approval_id', 'fine_id', 'requested_amount', 'status', 'draft_only', 'balance_changed'],
    'approval.required': ['waiver_id', 'approval_id', 'message'],
    'approval.received': ['decision', 'actor', 'role', 'demo_identity'],
    'execution.completed': ['execution_id', 'fine_status', 'amount_waived', 'remaining_outstanding', 'replayed'],
    'run.completed': ['status', 'message', 'answer_source', 'safety_degraded', 'degraded'],
    'run.failed': ['error'],
  };
  const keys = fieldsByEvent[event.event] ?? Object.keys(data);
  const summary: Array<[string, string]> = [];
  for (const key of keys) {
    const value = scalar(data[key]);
    if (value !== undefined && value !== '') {
      summary.push([key, value]);
    }
  }
  return summary;
}

export function extractCitations(value: unknown): CitationView[] {
  if (!Array.isArray(value)) {
    return [];
  }
  const result: CitationView[] = [];
  for (const item of value) {
    if (typeof item !== 'object' || item === null) {
      continue;
    }
    const record = item as Record<string, unknown>;
    if (typeof record.document_id === 'string' && typeof record.section === 'string') {
      result.push({
        document_id: record.document_id,
        section: record.section,
        title: typeof record.title === 'string' ? record.title : undefined,
        section_title: typeof record.section_title === 'string' ? record.section_title : undefined,
        effective_date: typeof record.effective_date === 'string' ? record.effective_date : '',
        citation_reference:
          typeof record.citation_reference === 'string' ? record.citation_reference : `${record.document_id}#${record.section}`,
      });
    }
  }
  return result;
}

export function stringField(data: Record<string, unknown>, key: string): string | undefined {
  const value = data[key];
  return typeof value === 'string' ? value : undefined;
}

export function displayValue(value: unknown): string {
  return scalar(value) ?? '';
}
