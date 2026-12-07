import { formatAmount, formatDateTime, statusBadgeClass } from "@/lib/format";
import type { NeedsAPerson, OutboxMessage } from "@/lib/types";

interface SidePanelProps {
  needsAPerson: NeedsAPerson[];
  history: OutboxMessage[];
}

export default function SidePanel({ needsAPerson, history }: SidePanelProps) {
  return (
    <aside className="flex flex-col gap-6">
      <section className="rounded-lg border border-zinc-200 dark:border-zinc-800">
        <header className="border-b border-zinc-200 bg-amber-50 px-3 py-2 text-sm font-medium text-amber-800 dark:border-zinc-800 dark:bg-amber-950 dark:text-amber-300">
          Needs a person ({needsAPerson.length})
        </header>
        <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
          {needsAPerson.map((n) => (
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
          {needsAPerson.length === 0 && (
            <li className="px-3 py-2 text-sm text-zinc-500">No one waiting on us.</li>
          )}
        </ul>
      </section>

      <section className="rounded-lg border border-zinc-200 dark:border-zinc-800">
        <header className="border-b border-zinc-200 bg-zinc-100 px-3 py-2 text-sm font-medium text-zinc-600 dark:border-zinc-800 dark:bg-zinc-800 dark:text-zinc-300">
          History ({history.length})
        </header>
        <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
          {history.map((m) => (
            <li key={m.id} className="flex flex-col gap-1 px-3 py-2 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-medium">{m.customer_name}</span>
                <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${statusBadgeClass(m.status)}`}>
                  {m.status}
                </span>
              </div>
              <span className="text-xs text-zinc-500">{formatDateTime(m.updated_at)}</span>
              {m.status === "blocked" && m.status_note && (
                <span className="text-xs text-red-600 dark:text-red-400">{m.status_note}</span>
              )}
            </li>
          ))}
          {history.length === 0 && (
            <li className="px-3 py-2 text-sm text-zinc-500">Nothing sent yet.</li>
          )}
        </ul>
      </section>
    </aside>
  );
}
