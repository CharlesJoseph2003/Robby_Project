"use client";

import { useState } from "react";
import { runIngest, generateDrafts, ApiError } from "@/lib/api";
import type { DraftsResponse, IngestResponse } from "@/lib/types";

interface NowBarProps {
  now: string;
  onNowChange: (now: string) => void;
  onChanged: () => void;
}

export default function NowBar({ now, onNowChange, onChanged }: NowBarProps) {
  const [draftNow, setDraftNow] = useState(now);
  const [ingesting, setIngesting] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [ingestResult, setIngestResult] = useState<IngestResponse | null>(null);
  const [draftsResult, setDraftsResult] = useState<DraftsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  function applyNow() {
    onNowChange(draftNow.trim());
    onChanged();
  }

  async function handleIngest() {
    setIngesting(true);
    setError(null);
    try {
      const result = await runIngest();
      setIngestResult(result);
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load data");
    } finally {
      setIngesting(false);
    }
  }

  async function handleGenerateDrafts() {
    setDrafting(true);
    setError(null);
    try {
      const result = await generateDrafts(now || undefined);
      setDraftsResult(result);
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to generate drafts");
    } finally {
      setDrafting(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-zinc-600 dark:text-zinc-400">
            Now (ISO8601 UTC, blank = real time)
          </span>
          <input
            type="text"
            value={draftNow}
            onChange={(e) => setDraftNow(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && applyNow()}
            placeholder="2026-08-16T00:00:00Z"
            className="w-64 rounded border border-zinc-300 bg-white px-2 py-1 font-mono text-sm dark:border-zinc-700 dark:bg-zinc-950"
          />
        </label>
        <button
          onClick={applyNow}
          className="rounded bg-zinc-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-zinc-700 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
        >
          Apply
        </button>

        <div className="ml-auto flex gap-2">
          <button
            onClick={handleIngest}
            disabled={ingesting}
            className="rounded border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
          >
            {ingesting ? "Loading…" : "1. Load data"}
          </button>
          <button
            onClick={handleGenerateDrafts}
            disabled={drafting}
            className="rounded border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-50 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
          >
            {drafting ? "Drafting…" : "4. Generate drafts"}
          </button>
        </div>
      </div>

      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}

      {ingestResult && (
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          Loaded: quotes {ingestResult.quotes.inserted} new /{" "}
          {ingestResult.quotes.duplicates_skipped} already there /{" "}
          {ingestResult.quotes.invalid_skipped} skipped · events{" "}
          {ingestResult.events.inserted} new / {ingestResult.events.duplicates_skipped} already
          there / {ingestResult.events.invalid_skipped} skipped
        </p>
      )}

      {draftsResult && (
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          Drafts: {draftsResult.follow_ups_considered} follow-ups considered →{" "}
          {draftsResult.drafts_created} created, {draftsResult.drafts_already_existed} already
          existed, {draftsResult.drafts_cancelled} cancelled
        </p>
      )}
    </div>
  );
}
