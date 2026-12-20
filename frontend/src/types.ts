// The shapes the API returns. docs/api.md describes each route.
// All times are whole seconds since the Unix epoch.

export type CaseStatus =
  | "OPEN" // waiting for a volunteer
  | "OFFERED" // offered to a few volunteers
  | "ASSIGNED" // one volunteer is on the way
  | "ON_SCENE" // that volunteer has arrived
  | "RESOLVED"
  | "CANCELLED"
  | "EXPIRED";

export type Outcome =
  | "BLANKET_GIVEN"
  | "MOVED_TO_SHELTER"
  | "DECLINED_HELP"
  | "NOT_FOUND"
  | "DUPLICATE"
  | "MEDICAL_HANDOVER";

export type VolunteerStatus = "OFF_DUTY" | "AVAILABLE" | "BUSY";
export type PriorityBand = "URGENT" | "HIGH" | "NORMAL";
export type Place = [lat: number, lon: number];

export interface Case {
  case_id: string;
  lat: number;
  lon: number;
  status: CaseStatus;
  opened_at: number;
  people_count: number;
  report_count: number;
  unresponsive: boolean;
  child: boolean;
  elderly: boolean;
  note: string;
  priority: number;
  priority_band: PriorityBand;
  priority_reasons: Record<string, number>;
  feels_like_c: number | null;
  offer_round: number;
  offered_to: string[];
  assigned_volunteer: string | null;
  assigned_at: number | null;
  arrived_at: number | null;
  closed_at: number | null;
  outcome: Outcome | null;
  needs_attention: boolean;
}

export interface Volunteer {
  volunteer_id: string;
  name: string;
  status: VolunteerStatus;
  lat: number | null;
  lon: number | null;
  last_seen: number | null;
  blankets: number;
  current_case: string | null;
  cases_closed: number;
}

export interface Offer {
  case_id: string;
  round: number;
  expires_at: number;
  distance_m: number;
  lat: number;
  lon: number;
  priority_band: PriorityBand;
  people_count: number;
  unresponsive: boolean;
  child: boolean;
  elderly: boolean;
  note: string;
}

export interface Inbox {
  me: Volunteer;
  current_case: Case | null;
  offers: Offer[];
}

export interface Tracking {
  status: CaseStatus;
  outcome: Outcome | null;
  report_count: number;
  opened_at: number;
  assigned_at: number | null;
  arrived_at: number | null;
  closed_at: number | null;
  volunteer: { first_name: string; distance_m: number | null } | null;
}

/** Counts anyone may see: is someone out there tonight? */
export interface PublicStatus {
  volunteers_on_duty: number;
  waiting: number;
  reached_last_24_hours: number;
  typical_wait_seconds: number | null;
}

export interface ClosedCase {
  case_id: string;
  lat: number;
  lon: number;
  status: CaseStatus;
  outcome: Outcome | null;
  closed_at: number;
}

export interface Results {
  closed: number;
  resolved: number;
  expired: number;
  by_outcome: Partial<Record<Outcome, number>>;
  median_seconds_to_assign: number | null;
  median_seconds_to_close: number | null;
}

export interface Board {
  cases: Case[];
  volunteers: Volunteer[];
  closed: ClosedCase[];
  last_24_hours: Results;
}

export interface HistoryEvent {
  at: number;
  kind: string;
  detail: Record<string, string | number | null>;
}

export interface CaseDetail {
  case: Case;
  history: HistoryEvent[];
}

export interface StormResult {
  passed: boolean;
  ran_at: number;
  elapsed_ms: number;
  reports: {
    sent_at_once: number;
    same_report_retried: number;
    cases_created: number;
    reports_counted_by_case: number;
    reports_expected: number;
    asked_to_retry: number;
  };
  accepts: {
    volunteers_accepting_at_once: number;
    volunteers_offered_the_case: number;
    accepted: number;
    told_already_taken: number;
    asked_to_retry: number;
    unexpected_errors: number;
    volunteers_holding_the_case: number;
    leftover_offers: number;
  };
}

export interface NewReport {
  client_key: string;
  lat: number;
  lon: number;
  people_count: number;
  unresponsive: boolean;
  child: boolean;
  elderly: boolean;
  note: string;
}
