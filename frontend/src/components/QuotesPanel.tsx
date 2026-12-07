"use client";

import { useEffect, useState } from "react";
import { ApiError, getQuotesState } from "@/lib/api";
import { formatAmount, formatDateTime } from "@/lib/format";
import type { QuoteState } from "@/lib/types";

interface QuotesPanelProps {
  now: string;
}

// Keyed by `${now}:${refreshKey}` in the parent, so a change there remounts
// this component fresh rather than reacting to prop changes in an effect.
export default function QuotesPanel({ now }: QuotesPanelProps) {
  const [quotes, setQuotes] = useState<QuoteState[] | null>(null);
  const [asOf, setAsOf] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  function load() {
    setLoading(true);
    setError(null);
    getQuotesState(now || undefined)
      .then((res) => {
        setQuotes(res.quotes);
        setAsOf(res.now);
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : "Failed to load quote state");
      })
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
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">2. Quote state</h2>
        {asOf && (
          <span className="text-sm text-zinc-500">
            as of {formatDateTime(asOf)} ET ({quotes?.length ?? 0} quotes)
          </span>
        )}
      </div>

      {loading && <p className="text-sm text-zinc-500">Loading…</p>}
      {error && <p className="text-sm text-red-600 dark:text-red-400">{error}</p>}

      {quotes && (
        <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
          <table className="w-full min-w-[900px] text-sm">
            <thead className="bg-zinc-50 text-left text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
              <tr>
                <th className="px-3 py-2 font-medium">Quote</th>
                <th className="px-3 py-2 font-medium">Customer</th>
                <th className="px-3 py-2 font-medium">Amount</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium">Closed</th>
                <th className="px-3 py-2 font-medium">Waiting on us</th>
                <th className="px-3 py-2 font-medium">Follow-ups sent</th>
                <th className="px-3 py-2 font-medium">Views since contact</th>
                <th className="px-3 py-2 font-medium">Last contact</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {quotes.map((q) => (
                <tr key={q.quote_id}>
                  <td className="px-3 py-2 font-mono text-xs">{q.quote_id}</td>
                  <td className="px-3 py-2">{q.customer_name ?? "—"}</td>
                  <td className="px-3 py-2">{formatAmount(q.amount)}</td>
                  <td className="px-3 py-2">
                    {q.status}
                    {q.status_unknown && (
                      <span className="ml-1 text-amber-600 dark:text-amber-400">(unknown)</span>
                    )}
                  </td>
                  <td className="px-3 py-2">{q.closed ? "Yes" : "No"}</td>
                  <td className="px-3 py-2">{q.customer_waiting ? "Yes" : "No"}</td>
                  <td className="px-3 py-2">{q.follow_ups_sent}</td>
                  <td className="px-3 py-2">
                    {q.never_opened ? "never opened" : q.views_since_last_contact}
                  </td>
                  <td className="px-3 py-2 text-xs text-zinc-500">
                    {formatDateTime(q.last_contact_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
