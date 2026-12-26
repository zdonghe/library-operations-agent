import type {
  ApprovalOutcome,
  DemoRole,
  MetaResponse,
  PendingApprovalItem,
  ProblemDetail,
  RunView,
  WorkflowEvent,
} from './types';

export class ApiProblem extends Error {
  readonly status: number;
  readonly code: string;
  readonly title: string;
  readonly detail: string;

  constructor(status: number, title: string, detail: string, code: string) {
    super(detail);
    this.name = 'ApiProblem';
    this.status = status;
    this.title = title;
    this.detail = detail;
    this.code = code;
  }
}

async function toProblem(response: Response): Promise<ApiProblem> {
  let body: ProblemDetail;
  try {
    body = (await response.json()) as ProblemDetail;
  } catch {
    body = {};
  }
  const title = typeof body.title === 'string' ? body.title : 'Request failed';
  const detail =
    typeof body.detail === 'string' && body.detail.trim().length > 0
      ? body.detail
      : `The service returned status ${response.status}.`;
  const code = typeof body.code === 'string' ? body.code : 'request_failed';
  return new ApiProblem(response.status, title, detail, code);
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiProblem(0, 'Network error', 'The service could not be reached. Check that the BFF is running.', 'network_error');
  }
  if (!response.ok) {
    throw await toProblem(response);
  }
  return (await response.json()) as T;
}

export interface SseParser {
  feed(chunk: string): void;
  flush(): void;
}

function isWorkflowEvent(value: unknown): value is WorkflowEvent {
  if (typeof value !== 'object' || value === null) {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.event === 'string' &&
    typeof candidate.run_id === 'string' &&
    typeof candidate.sequence === 'number' &&
    typeof candidate.data === 'object' &&
    candidate.data !== null
  );
}

export function createSseParser(onEvent: (event: WorkflowEvent) => void): SseParser {
  let buffer = '';

  const emitBlock = (block: string): void => {
    let eventName: string | undefined;
    const dataLines: string[] = [];
    for (const rawLine of block.split('\n')) {
      const line = rawLine.replace(/\r$/, '');
      if (!line || line.startsWith(':')) {
        continue;
      }
      if (line.startsWith('event:')) {
        eventName = line.slice('event:'.length).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice('data:'.length).trimStart());
      }
    }
    if (!eventName || dataLines.length === 0) {
      return;
    }
    try {
      const parsed: unknown = JSON.parse(dataLines.join('\n'));
      if (isWorkflowEvent(parsed) && parsed.event === eventName) {
        onEvent(parsed);
      }
    } catch {
      // Malformed SSE frames are ignored; the server emits complete JSON frames.
    }
  };

  return {
    feed(chunk: string): void {
      buffer += chunk;
      buffer = buffer.replace(/\r\n/g, '\n');
      let boundary = buffer.indexOf('\n\n');
      while (boundary >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        if (block.trim().length > 0) {
          emitBlock(block);
        }
        boundary = buffer.indexOf('\n\n');
      }
    },
    flush(): void {
      if (buffer.trim().length > 0) {
        emitBlock(buffer);
      }
      buffer = '';
    },
  };
}

export async function streamRun(
  message: string,
  role: DemoRole,
  onEvent: (event: WorkflowEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch('/api/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Demo-Role': role },
      body: JSON.stringify({ message }),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error;
    }
    throw new ApiProblem(0, 'Network error', 'The service could not be reached. Check that the BFF is running.', 'network_error');
  }
  if (!response.ok) {
    throw await toProblem(response);
  }
  if (!response.body) {
    throw new ApiProblem(502, 'Streaming unavailable', 'The response did not include an event stream.', 'stream_unavailable');
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = createSseParser(onEvent);
  for (;;) {
    const { value, done } = await reader.read();
    if (done) {
      break;
    }
    parser.feed(decoder.decode(value, { stream: true }));
  }
  parser.feed(decoder.decode());
  parser.flush();
}

export function fetchMeta(): Promise<MetaResponse> {
  return requestJson<MetaResponse>('/api/meta');
}

export function fetchApprovals(role: DemoRole): Promise<PendingApprovalItem[]> {
  return requestJson<PendingApprovalItem[]>('/api/approvals', { headers: { 'X-Demo-Role': role } });
}

export function fetchRun(runId: string): Promise<RunView> {
  return requestJson<RunView>(`/api/runs/${encodeURIComponent(runId)}`);
}

export function fetchWaiverRun(waiverId: string): Promise<RunView> {
  return requestJson<RunView>(`/api/waivers/${encodeURIComponent(waiverId)}/run`);
}

export function approveWaiver(waiverId: string, comment: string | undefined, role: DemoRole): Promise<ApprovalOutcome> {
  return requestJson<ApprovalOutcome>(`/api/approvals/${encodeURIComponent(waiverId)}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Demo-Role': role },
    body: JSON.stringify({ comment: comment ?? null }),
  });
}

export function rejectWaiver(waiverId: string, comment: string, role: DemoRole): Promise<ApprovalOutcome> {
  return requestJson<ApprovalOutcome>(`/api/approvals/${encodeURIComponent(waiverId)}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Demo-Role': role },
    body: JSON.stringify({ comment }),
  });
}
