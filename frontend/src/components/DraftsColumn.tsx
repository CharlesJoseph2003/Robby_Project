"use client";

import { useState } from "react";
import { ApiError, approveAndSend, stopDraft } from "@/lib/api";
import { formatAmount } from "@/lib/format";
import type { DraftCard } from "@/lib/enrich";

const MAX_FOLLOW_UPS = 3;

interface DraftsColumnProps {
  drafts: DraftCard[];
  nowUtc: string | undefined;
  onChanged: () => void;
}

export default function DraftsColumn({ drafts, nowUtc, onChanged }: DraftsColumnProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  async function handleApproveAndSend(card: DraftCard) {
    setBusyId(card.id);
    setErrors((prev) => ({ ...prev, [card.id]: "" }));
    try {
      const edited = edits[card.id];
      await approveAndSend(card.id, nowUtc, edited && edited !== card.message_text ? edited : undefined);
      setEditingId(null);
      onChanged();
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [card.id]: err instanceof ApiError ? err.message : "Could not approve & send",
      }));
    } finally {
      setBusyId(null);
    }
  }

  async function handleStop(card: DraftCard) {
    setBusyId(card.id);
    setErrors((prev) => ({ ...prev, [card.id]: "" }));
    try {
      await stopDraft(card.id);
      onChanged();
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [card.id]: err instanceof ApiError ? err.message : "Could not stop",
      }));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">Drafts to review ({drafts.length})</h2>

      {drafts.length === 0 && (
        <p className="rounded-lg border border-dashed border-zinc-300 p-4 text-sm text-zinc-500 dark:border-zinc-700">
          Nothing waiting on review. Hit Run to pull in the latest follow-ups.
        </p>
      )}

      {drafts.map((card) => {
        const isEditing = editingId === card.id;
        const isBusy = busyId === card.id;
        return (
          <div
            key={card.id}
            className="flex flex-col gap-2 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800"
          >
            <div className="flex items-center justify-between">
              <span className="font-medium">{card.customer_name}</span>
              <span className="text-sm text-zinc-500">{formatAmount(card.amount)}</span>
            </div>
            <div className="text-xs text-zinc-500">
              Follow-up {card.follow_up_number} of {MAX_FOLLOW_UPS}
            </div>
            <p className="text-xs text-zinc-500">{card.reason}</p>

            {isEditing ? (
              <textarea
                value={edits[card.id] ?? card.message_text}
                onChange={(e) => setEdits((prev) => ({ ...prev, [card.id]: e.target.value }))}
                rows={4}
                className="w-full rounded border border-zinc-300 bg-white p-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              />
            ) : (
              <p className="whitespace-pre-wrap text-sm">
                {edits[card.id] ?? card.message_text}
              </p>
            )}

            {errors[card.id] && (
              <p className="text-xs text-red-600 dark:text-red-400">{errors[card.id]}</p>
            )}

            <div className="flex gap-2 pt-1">
              <button
                onClick={() => handleApproveAndSend(card)}
                disabled={isBusy}
                className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                Approve &amp; send
              </button>
              <button
                onClick={() => setEditingId(isEditing ? null : card.id)}
                disabled={isBusy}
                className="rounded border border-zinc-300 px-3 py-1.5 text-xs font-medium hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
              >
                {isEditing ? "Cancel edit" : "Edit"}
              </button>
              <button
                onClick={() => handleStop(card)}
                disabled={isBusy}
                className="rounded border border-zinc-300 px-3 py-1.5 text-xs font-medium hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
              >
                Stop
              </button>
            </div>
          </div>
        );
      })}
    </section>
  );
}
