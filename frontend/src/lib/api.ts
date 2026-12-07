import type {
  DraftsResponse,
  FollowupsResponse,
  IngestResponse,
  OutboxListResponse,
  OutboxMessage,
  QuotesStateResponse,
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore: no JSON body
    }
    throw new ApiError(res.status, detail);
  }

  return (await res.json()) as T;
}

function nowParam(now?: string): string {
  return now ? `?now=${encodeURIComponent(now)}` : "";
}

export function runIngest(): Promise<IngestResponse> {
  return request<IngestResponse>("/ingest/run", { method: "POST" });
}

export function getQuotesState(now?: string): Promise<QuotesStateResponse> {
  return request<QuotesStateResponse>(`/quotes/state${nowParam(now)}`);
}

export function getFollowups(now?: string): Promise<FollowupsResponse> {
  return request<FollowupsResponse>(`/quotes/followups${nowParam(now)}`);
}

export function generateDrafts(now?: string): Promise<DraftsResponse> {
  return request<DraftsResponse>(`/outbox/drafts${nowParam(now)}`, { method: "POST" });
}

export function listOutbox(status?: string): Promise<OutboxListResponse> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return request<OutboxListResponse>(`/outbox${query}`);
}

export function approveDraft(id: string, messageText?: string): Promise<OutboxMessage> {
  return request<OutboxMessage>(`/outbox/${encodeURIComponent(id)}/approve`, {
    method: "POST",
    body: JSON.stringify(messageText ? { message_text: messageText } : {}),
  });
}

export function stopDraft(id: string): Promise<OutboxMessage> {
  return request<OutboxMessage>(`/outbox/${encodeURIComponent(id)}/stop`, { method: "POST" });
}

export function sendDraft(id: string, now?: string): Promise<OutboxMessage> {
  return request<OutboxMessage>(`/outbox/${encodeURIComponent(id)}/send${nowParam(now)}`, {
    method: "POST",
  });
}

/** Approve then immediately send, as one reviewer action. If approval
 * succeeds but the send itself errors (not just comes back "blocked" --
 * an actual thrown error), the message is left "approved" for a retry. */
export async function approveAndSend(
  id: string,
  now?: string,
  messageText?: string
): Promise<OutboxMessage> {
  await approveDraft(id, messageText);
  return sendDraft(id, now);
}
