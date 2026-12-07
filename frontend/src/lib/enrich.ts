import type { FollowUp, NotEligible, OutboxMessage, QuoteState } from "./types";

export interface DraftCard {
  id: string;
  quote_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  tech_name: string | null;
  amount: number | null;
  reason: string;
  follow_up_number: number;
  message_text: string;
}

/** Only "draft" rows, ordered the same way the policy ranks follow-ups
 * (biggest amount first, then most views since last contact) -- that's
 * exactly the order `follow_ups` already comes back in, so a draft just
 * inherits its quote's position there. A draft whose quote has since
 * fallen off the list (stale until the next Run) sorts last. */
export function buildDraftCards(
  outbox: OutboxMessage[],
  followUps: FollowUp[],
  quotes: QuoteState[]
): DraftCard[] {
  const rankByQuoteId = new Map(followUps.map((f, i) => [f.quote_id, i]));
  const amountByQuoteId = new Map(followUps.map((f) => [f.quote_id, f.amount]));
  const amountFallback = new Map(quotes.map((q) => [q.quote_id, q.amount]));

  const ranked = outbox
    .filter((m) => m.status === "draft")
    .map((m) => {
      const card: DraftCard = {
        id: m.id,
        quote_id: m.quote_id,
        customer_name: m.customer_name,
        customer_phone: m.customer_phone,
        tech_name: m.tech_name,
        amount: amountByQuoteId.get(m.quote_id) ?? amountFallback.get(m.quote_id) ?? null,
        reason: m.reason ?? "",
        follow_up_number: m.follow_up_number ?? 1,
        message_text: m.message_text ?? "",
      };
      const rank = rankByQuoteId.get(m.quote_id) ?? Number.POSITIVE_INFINITY;
      return { card, rank };
    });

  ranked.sort((a, b) => a.rank - b.rank || a.card.id.localeCompare(b.card.id));
  return ranked.map((r) => r.card);
}

const HISTORY_STATUSES = new Set(["sent", "stopped", "blocked"]);

export function buildHistory(outbox: OutboxMessage[]): OutboxMessage[] {
  return outbox
    .filter((m) => HISTORY_STATUSES.has(m.status))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

/** The policy only ever says "closed status" for an accepted or
 * dismissed quote -- look up which one actually happened so the UI can
 * say something a person would recognize. */
export function describeNotEligible(entry: NotEligible, quotes: QuoteState[]): string {
  if (entry.not_eligible_reason !== "closed status") return entry.not_eligible_reason;
  const quote = quotes.find((q) => q.quote_id === entry.quote_id);
  if (quote?.status === "accepted") return "Accepted";
  if (quote?.status === "dismissed") return "Dismissed";
  return "Accepted or dismissed";
}
