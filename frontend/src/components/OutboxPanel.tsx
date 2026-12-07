"use client";

import { useEffect, useState } from "react";
import { ApiError, approveDraft, listOutbox, sendDraft, stopDraft } from "@/lib/api";
import { formatDateTime, statusBadgeClass } from "@/lib/format";
import type { OutboxMessage, OutboxStatus } from "@/lib/types";

interface OutboxPanelProps {
  now: string;
  onChanged: () => void;
}

const STATUS_FILTERS: Array<OutboxStatus | "all"> = [
  "all",
  "draft",
  "approved",
  "sending",
  "stopped",
  "cancelled",
  "sent",
  "blocked",
];

// Keyed by `${now}:${refreshKey}` in the parent, so an ingest/drafts/send
// action remounts this fresh rather than reacting to a prop change here.
export default function OutboxPanel({ now, onChanged }: OutboxPanelProps) {
  const [messages, setMessages] = useState<OutboxMessage[] | null>(null);
  const [filter, setFilter] = useState<OutboxStatus | "all">("all");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [localError, setLocalError] = useState<Record<string, string>>({});

  function load() {
    setLoading(true);
    setError(null);
    listOutbox(filter === "all" ? undefined : filter)
      .then((res) => setMessages(res.messages))
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load outbox"))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  function textFor(m: OutboxMessage): string {
    return drafts[m.id] ?? m.message_text ?? "";
  }

  async function runAction(id: string, action: () => Promise<OutboxMessage>) {
    setBusyId(id);
    setLocalError((prev) => ({ ...prev, [id]: "" }));
    try {
      await action();
      load();
      onChanged();
    } catch (err) {
      setLocalError((prev) => ({
        ...prev,
        [id]: err instanceof ApiError ? err.message : "Action failed",
      }));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">5–6. Outbox: review, approve, send</h2>
        <div className="flex items-center gap-2 text-sm">
          <span className="text-zinc-500">Filter:</span>
          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value as OutboxStatus | "all")}
            className="rounded border border-zinc-300 bg-white px-2 py-1 dark:border-zinc-700 dark:bg-zinc-950"
          >
            {STATUS_FILTERS.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading && <p className="text-sm text-zinc-500">Loading…</p>}
      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}

      <div className="flex flex-col gap-3">
        {messages?.map((m) => (
          <div
            key={m.id}
            className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-zinc-500">{m.id}</span>
                <span
                  className={`rounded px-2 py-0.5 text-xs font-medium ${statusBadgeClass(m.status)}`}
                >
                  {m.status}
                </span>
              </div>
              <span className="text-xs text-zinc-500">
                {m.customer_name} · {m.tech_name} · {m.customer_phone} · follow-up #
                {m.follow_up_number}
              </span>
            </div>

            <p className="mt-1 text-xs text-zinc-500">{m.reason}</p>

            {m.status === "draft" ? (
              <textarea
                value={textFor(m)}
                onChange={(e) =>
                  setDrafts((prev) => ({ ...prev, [m.id]: e.target.value }))
                }
                rows={3}
                className="mt-2 w-full rounded border border-zinc-300 bg-white p-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              />
            ) : (
              <p className="mt-2 whitespace-pre-wrap rounded bg-zinc-50 p-2 text-sm dark:bg-zinc-900">
                {m.message_text}
              </p>
            )}

            {m.status_note && (
              <p className="mt-1 text-xs text-red-600 dark:text-red-400">
                Note: {m.status_note}
              </p>
            )}

            <p className="mt-1 text-xs text-zinc-400">
              created {formatDateTime(m.created_at)} · updated {formatDateTime(m.updated_at)}
            </p>

            {localError[m.id] && (
              <p className="mt-1 text-xs text-red-600 dark:text-red-400">{localError[m.id]}</p>
            )}

            <div className="mt-2 flex gap-2">
              {m.status === "draft" && (
                <>
                  <button
                    disabled={busyId === m.id}
                    onClick={() =>
                      runAction(m.id, () => approveDraft(m.id, drafts[m.id] || undefined))
                    }
                    className="rounded bg-blue-600 px-3 py-1 text-xs font-medium text-white hover:bg-blue-500 disabled:opacity-50"
                  >
                    Approve
                  </button>
                  <button
                    disabled={busyId === m.id}
                    onClick={() => runAction(m.id, () => stopDraft(m.id))}
                    className="rounded border border-zinc-300 px-3 py-1 text-xs font-medium hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
                  >
                    Stop
                  </button>
                </>
              )}
              {m.status === "approved" && (
                <button
                  disabled={busyId === m.id}
                  onClick={() => runAction(m.id, () => sendDraft(m.id, now || undefined))}
                  className="rounded bg-emerald-600 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  Send
                </button>
              )}
            </div>
          </div>
        ))}

        {messages && messages.length === 0 && (
          <p className="text-sm text-zinc-500">No messages for this filter.</p>
        )}
      </div>
    </div>
  );
}
