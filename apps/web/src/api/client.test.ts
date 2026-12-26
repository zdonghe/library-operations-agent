import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiProblem, createSseParser, streamRun } from './client';
import type { WorkflowEvent } from './types';

function frame(event: string, data: Record<string, unknown>): string {
  return `event: ${event}\ndata: ${JSON.stringify({ event, run_id: 'run-1', sequence: 1, data })}\n\n`;
}

describe('createSseParser', () => {
  it('parses frames split across chunks and multiple frames per chunk', () => {
    const received: WorkflowEvent[] = [];
    const parser = createSseParser((event) => received.push(event));
    const first = frame('run.started', { mode: 'offline' });
    const second = frame('route.selected', { route: 'policy_question' });
    parser.feed(first.slice(0, 17));
    parser.feed(first.slice(17) + second);
    expect(received).toHaveLength(2);
    expect(received[0].event).toBe('run.started');
    expect(received[0].data.mode).toBe('offline');
    expect(received[1].data.route).toBe('policy_question');
  });

  it('normalizes CRLF and supports multi-line data and trailing frames on flush', () => {
    const received: WorkflowEvent[] = [];
    const parser = createSseParser((event) => received.push(event));
    parser.feed(
      ': keep-alive comment\r\n\r\nevent: run.completed\r\ndata: {"event":"run.completed",\r\ndata: "run_id":"run-2","sequence":3,"data":{"status":"answered"}}\r\n\r\n',
    );
    expect(received).toHaveLength(1);
    expect(received[0].run_id).toBe('run-2');
    expect(received[0].data.status).toBe('answered');

    parser.feed('event: run.failed\ndata: {"event":"run.failed","run_id":"run-3","sequence":1,"data":{"error":"safe"}}');
    parser.flush();
    expect(received).toHaveLength(2);
    expect(received[1].event).toBe('run.failed');
  });

  it('ignores malformed JSON, mismatched event names, and incomplete blocks', () => {
    const received: WorkflowEvent[] = [];
    const parser = createSseParser((event) => received.push(event));
    parser.feed('event: run.started\ndata: {not json}\n\n');
    parser.feed('event: run.started\ndata: {"event":"route.selected","run_id":"run-1","sequence":1,"data":{}}\n\n');
    parser.feed('event: run.completed\ndata: {"event":"run.completed","run_id":"run-1","sequence":2}\n\n');
    expect(received).toEqual([]);
  });
});

describe('streamRun', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('posts JSON with the demo role header and delivers decoded SSE events', async () => {
    const encoder = new TextEncoder();
    const chunks = [
      encoder.encode('event: run.started\ndata: {"event":"run.started","run_id":"r1","sequence":1,"data":{"mode":"offline"}}\n\n'),
      encoder.encode('event: run.completed\ndata: {"event":"run.completed","run_id":"r1","sequence":2,"data":{"status":"out_of_scope"}}\n\n'),
    ];
    let index = 0;
    const reader = {
      read: async () => (index < chunks.length ? { done: false, value: chunks[index++] } : { done: true, value: undefined }),
    };
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, body: { getReader: () => reader } });
    vi.stubGlobal('fetch', fetchMock);

    const events: WorkflowEvent[] = [];
    await streamRun('What is the weather?', 'staff', (event) => events.push(event));

    expect(events.map((event) => event.event)).toEqual(['run.started', 'run.completed']);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/runs');
    expect(init.method).toBe('POST');
    expect(init.headers).toMatchObject({ 'Content-Type': 'application/json', 'X-Demo-Role': 'staff' });
    expect(JSON.parse(String(init.body))).toEqual({ message: 'What is the weather?' });
  });

  it('maps problem+json error responses to ApiProblem without losing code or detail', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 403,
      json: async () => ({ title: 'Role not allowed', detail: 'Supervisor demo role is required.', code: 'role_not_allowed' }),
    });
    vi.stubGlobal('fetch', fetchMock);

    await expect(streamRun('hello', 'staff', () => undefined)).rejects.toMatchObject({
      name: 'ApiProblem',
      status: 403,
      code: 'role_not_allowed',
      message: 'Supervisor demo role is required.',
    });
  });

  it('reports network failures and missing bodies safely', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')));
    await expect(streamRun('hello', 'staff', () => undefined)).rejects.toMatchObject({ code: 'network_error', status: 0 });

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, body: null }));
    await expect(streamRun('hello', 'staff', () => undefined)).rejects.toBeInstanceOf(ApiProblem);
  });
});
