// Mirrors the FastAPI backend's response shapes (see backend/README.md).

export interface QuoteState {
  quote_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  tech_name: string | null;
  amount: number | null;
  status: string | null;
  status_unknown: boolean;
  closed: boolean;
  closed_at: string | null;
  created_at: string | null;
  quote_sent_at: string | null;
  last_contact_at: string | null;
  customer_waiting: boolean;
  waiting_since: string | null;
  follow_ups_sent: number;
  views_since_last_contact: number;
  last_view_at: string | null;
  never_opened: boolean;
  phone_last_message_at: string | null;
}

export interface QuotesStateResponse {
  now: string;
  quotes: QuoteState[];
}

export interface FollowUp {
  quote_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  tech_name: string | null;
  amount: number;
  reason_code: "viewed" | "big_quote_gone_quiet" | "never_opened";
  reason: string;
  follow_up_number: number;
}

export interface NeedsAPerson {
  quote_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  tech_name: string | null;
  amount: number;
  waiting_since: string | null;
  note: string | null;
}

export interface NotEligible {
  quote_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  tech_name: string | null;
  amount: number;
  not_eligible_reason: string;
}

export interface FollowupsResponse {
  now: string;
  follow_ups: FollowUp[];
  needs_a_person: NeedsAPerson[];
  not_eligible: NotEligible[];
}

export type OutboxStatus =
  | "draft"
  | "approved"
  | "sending"
  | "stopped"
  | "cancelled"
  | "sent"
  | "blocked";

export interface OutboxMessage {
  id: string;
  quote_id: string;
  customer_name: string | null;
  customer_phone: string | null;
  tech_name: string | null;
  reason: string | null;
  follow_up_number: number | null;
  message_text: string | null;
  status: OutboxStatus;
  status_note: string | null;
  created_at: string;
  updated_at: string;
}

export interface OutboxListResponse {
  count: number;
  messages: OutboxMessage[];
}

export interface FileLoadSummary {
  source_file: string;
  found: boolean;
  parse_error?: boolean;
  total_records?: number;
  total_lines?: number;
  inserted: number;
  duplicates_skipped: number;
  invalid_skipped: number;
}

export interface IngestResponse {
  ran_at: string;
  db_path: string;
  quotes: FileLoadSummary;
  events: FileLoadSummary;
}

export interface DraftsResponse {
  now: string;
  follow_ups_considered: number;
  drafts_created: number;
  drafts_already_existed: number;
  drafts_cancelled: number;
}
