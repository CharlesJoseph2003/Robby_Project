"use client";

import { useEffect, useState } from "react";
import NowRunBar from "@/components/NowRunBar";
import DraftsColumn from "@/components/DraftsColumn";
import SidePanel from "@/components/SidePanel";
import DetailsSection from "@/components/DetailsSection";
import {
  ApiError,
  generateDrafts,
  getFollowups,
  getQuotesState,
  listOutbox,
  runIngest,
} from "@/lib/api";
import { buildDraftCards, buildHistory } from "@/lib/enrich";
import { utcIsoToZonedInputValue } from "@/lib/timezone";
import type { FollowupsResponse, OutboxMessage, QuoteState } from "@/lib/types";

const DEFAULT_NOW_UTC = "2026-08-16T00:00:00Z";

export default function Home() {
  const [nowUtc, setNowUtc] = useState<string | undefined>(DEFAULT_NOW_UTC);
  const [followups, setFollowups] = useState<FollowupsResponse | null>(null);
  const [outbox, setOutbox] = useState<OutboxMessage[]>([]);
  const [quotes, setQuotes] = useState<QuoteState[]>([]);
  const [running, setRunning] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refetchAll(now: string | undefined) {
    const [fu, ob, qs] = await Promise.all([getFollowups(now), listOutbox(), getQuotesState(now)]);
    setFollowups(fu);
    setOutbox(ob.messages);
    setQuotes(qs.quotes);
  }

  async function handleRun(now: string | undefined) {
    setNowUtc(now);
    setRunning(true);
    setError(null);
    try {
      const ingest = await runIngest();
      const drafts = await generateDrafts(now);
      await refetchAll(now);
      setSummary(
        `Loaded ${ingest.quotes.inserted + ingest.events.inserted} new record` +
          `${ingest.quotes.inserted + ingest.events.inserted === 1 ? "" : "s"} · ` +
          `${drafts.drafts_created} new draft${drafts.drafts_created === 1 ? "" : "s"}` +
          (drafts.drafts_cancelled > 0 ? `, ${drafts.drafts_cancelled} cancelled` : "")
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Run failed");
    } finally {
      setRunning(false);
    }
  }

  async function handleChanged() {
    try {
      await refetchAll(nowUtc);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to refresh");
    }
  }

  useEffect(() => {
    // Seed the page with data on first load -- same action as the Run
    // button, just fired once automatically.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    handleRun(DEFAULT_NOW_UTC);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const draftCards = followups ? buildDraftCards(outbox, followups.follow_ups, quotes) : [];
  const history = buildHistory(outbox);

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 bg-zinc-50 px-6 py-8 dark:bg-black">
      <header>
        <h1 className="text-2xl font-semibold">Robby Follow-Up Engine</h1>
        <p className="text-sm text-zinc-500">
          Review, approve or stop, and send quote follow-ups — nothing goes out without a
          person&apos;s approval.
        </p>
      </header>

      <NowRunBar
        defaultLocal={utcIsoToZonedInputValue(DEFAULT_NOW_UTC)}
        onRun={handleRun}
        running={running}
        summary={summary}
        error={error}
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[2fr_1fr]">
        <DraftsColumn drafts={draftCards} nowUtc={nowUtc} onChanged={handleChanged} />
        <SidePanel needsAPerson={followups?.needs_a_person ?? []} history={history} />
      </div>

      <DetailsSection notEligible={followups?.not_eligible ?? []} quotes={quotes} />
    </div>
  );
}
