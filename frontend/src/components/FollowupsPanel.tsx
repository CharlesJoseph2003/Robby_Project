"use client";

import { useEffect, useState } from "react";
import { ApiError, getFollowups } from "@/lib/api";
import { formatAmount, formatDateTime } from "@/lib/format";
import type { FollowupsResponse } from "@/lib/types";

interface FollowupsPanelProps {
  now: string;
}

// Keyed by `${now}:${refreshKey}` in the parent, so a change there remounts
// this component fresh rather than reacting to prop changes in an effect.
export default function FollowupsPanel({ now }: FollowupsPanelProps) {
  const [data, setData] = useState<FollowupsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  function load() {
    setLoading(true);
    setError(null);
    getFollowups(now || undefined)
      .then((res) => setData(res))
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Failed to load follow-ups")
      )
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    // Fetch-on-mount for this keyed instance (see the component comment
    // above) -- a safe, standard pattern despite the setter inside `load`.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">3. Who gets a follow-up</h2>
        {data && (
          <span className="text-sm text-zinc-500">as of {formatDateTime(data.now)} ET</span>
        )}
      </div>

      {loading && <p className="text-sm text-zinc-500">Loading…</p>}
      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}

      {data && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <section className="rounded-lg border border-zinc-200 dark:border-zinc-800">
            <header className="border-b border-zinc-200 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-800 dark:border-zinc-800 dark:bg-emerald-950 dark:text-emerald-300">
              Follow up ({data.follow_ups.length})
            </header>
            <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {data.follow_ups.map((f) => (
                <li key={f.quote_id} className="flex flex-col gap-1 px-3 py-2 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{f.customer_name}</span>
                    <span className="text-xs text-zinc-500">
                      {formatAmount(f.amount)} · #{f.follow_up_number}
                    </span>
                  </div>
                  <span className="text-xs text-zinc-500">{f.reason}</span>
                </li>
              ))}
              {data.follow_ups.length === 0 && (
                <li className="px-3 py-2 text-sm text-zinc-500">Nothing to follow up on.</li>
              )}
            </ul>
          </section>

          <section className="rounded-lg border border-zinc-200 dark:border-zinc-800">
            <header className="border-b border-zinc-200 bg-amber-50 px-3 py-2 text-sm font-medium text-amber-800 dark:border-zinc-800 dark:bg-amber-950 dark:text-amber-300">
              Needs a person ({data.needs_a_person.length})
            </header>
            <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {data.needs_a_person.map((n) => (
                <li key={n.quote_id} className="flex flex-col gap-1 px-3 py-2 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{n.customer_name}</span>
                    <span className="text-xs text-zinc-500">{formatAmount(n.amount)}</span>
                  </div>
                  <span className="text-xs text-zinc-500">
                    waiting since {formatDateTime(n.waiting_since)}
                    {n.note ? ` · ${n.note}` : ""}
                  </span>
                </li>
              ))}
              {data.needs_a_person.length === 0 && (
                <li className="px-3 py-2 text-sm text-zinc-500">No one waiting on us.</li>
              )}
            </ul>
          </section>

          <section className="rounded-lg border border-zinc-200 dark:border-zinc-800">
            <header className="border-b border-zinc-200 bg-zinc-100 px-3 py-2 text-sm font-medium text-zinc-600 dark:border-zinc-800 dark:bg-zinc-800 dark:text-zinc-300">
              Not eligible ({data.not_eligible.length})
            </header>
            <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {data.not_eligible.map((n) => (
                <li key={n.quote_id} className="flex flex-col gap-1 px-3 py-2 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{n.customer_name}</span>
                    <span className="text-xs text-zinc-500">{formatAmount(n.amount)}</span>
                  </div>
                  <span className="text-xs text-zinc-500">{n.not_eligible_reason}</span>
                </li>
              ))}
              {data.not_eligible.length === 0 && (
                <li className="px-3 py-2 text-sm text-zinc-500">Nothing ineligible.</li>
              )}
            </ul>
          </section>
        </div>
      )}
    </div>
  );
}
