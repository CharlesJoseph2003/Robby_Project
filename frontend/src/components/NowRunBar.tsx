"use client";

import { useState } from "react";
import { zonedInputValueToUtcIso } from "@/lib/timezone";

interface NowRunBarProps {
  defaultLocal: string;
  onRun: (nowUtc: string | undefined) => void;
  running: boolean;
  summary: string | null;
  error: string | null;
}

export default function NowRunBar({ defaultLocal, onRun, running, summary, error }: NowRunBarProps) {
  const [local, setLocal] = useState(defaultLocal);

  function handleRun() {
    onRun(local.trim() ? zonedInputValueToUtcIso(local) : undefined);
  }

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-zinc-600 dark:text-zinc-400">
            Now (Eastern time; blank = real time)
          </span>
          <input
            type="datetime-local"
            value={local}
            onChange={(e) => setLocal(e.target.value)}
            className="rounded border border-zinc-300 bg-white px-2 py-1 text-sm dark:border-zinc-700 dark:bg-zinc-950"
          />
        </label>

        <button
          onClick={handleRun}
          disabled={running}
          className="rounded bg-zinc-900 px-4 py-1.5 text-sm font-medium text-white hover:bg-zinc-700 disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
        >
          {running ? "Running…" : "Run"}
        </button>

        {local && (
          <button
            onClick={() => setLocal("")}
            className="text-xs text-zinc-500 underline hover:text-zinc-700 dark:hover:text-zinc-300"
          >
            use real time
          </button>
        )}
      </div>

      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}
      {summary && <p className="text-sm text-zinc-600 dark:text-zinc-400">{summary}</p>}
    </div>
  );
}
