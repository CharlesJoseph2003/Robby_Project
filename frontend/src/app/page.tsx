"use client";

import { useState } from "react";
import NowBar from "@/components/NowBar";
import QuotesPanel from "@/components/QuotesPanel";
import FollowupsPanel from "@/components/FollowupsPanel";
import OutboxPanel from "@/components/OutboxPanel";

type Tab = "followups" | "quotes" | "outbox";

export default function Home() {
  const [now, setNow] = useState("2026-08-16T00:00:00Z");
  const [refreshKey, setRefreshKey] = useState(0);
  const [tab, setTab] = useState<Tab>("followups");

  function bumpRefresh() {
    setRefreshKey((k) => k + 1);
  }

  const tabs: Array<{ id: Tab; label: string }> = [
    { id: "followups", label: "Follow-ups" },
    { id: "quotes", label: "Quote state" },
    { id: "outbox", label: "Outbox" },
  ];

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 bg-zinc-50 px-6 py-8 dark:bg-black">
      <header>
        <h1 className="text-2xl font-semibold">Robby Follow-Up Engine</h1>
        <p className="text-sm text-zinc-500">
          Load the data, see who&apos;s due a follow-up, draft messages in the tech&apos;s
          voice, review and approve or stop each one, then send — nothing goes out without a
          person&apos;s approval.
        </p>
      </header>

      <NowBar now={now} onNowChange={setNow} onChanged={bumpRefresh} />

      <nav className="flex gap-1 border-b border-zinc-200 dark:border-zinc-800">
        {tabs.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${
              tab === t.id
                ? "border-zinc-900 text-zinc-900 dark:border-zinc-100 dark:text-zinc-100"
                : "border-transparent text-zinc-500 hover:text-zinc-700 dark:hover:text-zinc-300"
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {tab === "followups" && (
        <FollowupsPanel key={`${now}:${refreshKey}`} now={now} />
      )}
      {tab === "quotes" && <QuotesPanel key={`${now}:${refreshKey}`} now={now} />}
      {tab === "outbox" && (
        <OutboxPanel key={`${now}:${refreshKey}`} now={now} onChanged={bumpRefresh} />
      )}

      <footer className="mt-4 text-xs text-zinc-400">
        After a message is sent, its message_sent event feeds back into the next run: advance
        &quot;Now&quot; past the cooldown window and re-check Follow-ups / Quote state — the
        contact and follow-up count will reflect it.
      </footer>
    </div>
  );
}
