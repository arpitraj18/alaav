// The app's vocabulary. Every status, outcome and event is named here once,
// so the same thing is called the same thing on every screen.

import { distance } from "./format";
import type { Case, HistoryEvent, Outcome } from "../types";

/** What a volunteer picks when closing a case. */
export const OUTCOME_CHOICES: { value: Outcome; label: string }[] = [
  { value: "BLANKET_GIVEN", label: "Gave a blanket" },
  { value: "MOVED_TO_SHELTER", label: "Took them to a shelter" },
  { value: "DECLINED_HELP", label: "They didn't want help" },
  { value: "NOT_FOUND", label: "Couldn't find anyone" },
  { value: "MEDICAL_HANDOVER", label: "Handed over to medical help" },
  { value: "DUPLICATE", label: "Someone else was already helping" },
];

/** The same outcomes, as told to the person who made the report. */
export const OUTCOME_FOR_REPORTER: Record<Outcome, string> = {
  BLANKET_GIVEN: "They were given a blanket.",
  MOVED_TO_SHELTER: "They were taken to a shelter.",
  DECLINED_HELP: "A volunteer reached them. They didn't want help tonight.",
  NOT_FOUND: "A volunteer went, but couldn't find anyone there.",
  MEDICAL_HANDOVER: "They were handed over to medical help.",
  DUPLICATE: "Someone else was already helping them.",
};

export function outcomeLabel(outcome: Outcome | null | undefined): string {
  return OUTCOME_CHOICES.find((choice) => choice.value === outcome)?.label ?? "Closed";
}

/** Why a case ranks where it does, in the order worth reading. */
const REASONS: [key: string, label: string][] = [
  ["unresponsive", "Not responding"],
  ["child", "Child"],
  ["elderly", "Elderly"],
  ["more_people", "More than one person"],
  ["cold", "Cold night"],
  ["waiting", "Has been waiting"],
];

export function priorityReasons(
  reasons: Record<string, number>,
): { label: string; points: number }[] {
  return REASONS.filter(([key]) => reasons[key]).map(([key, label]) => ({
    label,
    points: reasons[key],
  }));
}

/** The short facts shown under a case's headline (see caseHeadline). */
export function facts(
  item: Pick<Case, "unresponsive" | "child" | "elderly" | "people_count">,
): string[] {
  const list: string[] = [];
  if (item.unresponsive) list.push("Not responding");
  if (item.child) list.push("Child");
  if (item.elderly) list.push("Elderly");
  // The headline already gives the count, except when it says "not responding".
  if (item.people_count > 1 && item.unresponsive) list.push(`${item.people_count} people`);
  return list;
}

export function caseHeadline(item: Pick<Case, "unresponsive" | "people_count">): string {
  if (item.unresponsive) return "Someone is not responding";
  if (item.people_count > 1) return `${item.people_count} people sleeping out`;
  return "Someone sleeping out";
}

const ATTENTION: Record<string, string> = {
  NO_VOLUNTEER_IN_RANGE: "no volunteer in range",
  SLOW_TO_ARRIVE: "the volunteer is taking a long time",
  LONG_ON_SCENE: "the volunteer has been there a long time",
};

/** One line of a case's history, for the coordinator. */
export function historyLine(event: HistoryEvent, nameOf: (volunteerId: string) => string): string {
  const d = event.detail;
  const who = typeof d.volunteer === "string" ? nameOf(d.volunteer) : "A volunteer";
  switch (event.kind) {
    case "CASE_OPENED":
      return "Reported";
    case "REPORT_MERGED":
      return `Reported again (${d.reports} reports now)`;
    case "ROUND_STARTED":
      return `Asked ${d.offered_to} within ${distance(Number(d.radius_m))} (round ${d.round})`;
    case "ROUND_EXPIRED":
      return `Nobody answered round ${d.round}`;
    case "DECLINED":
      return `${who} can't go`;
    case "ASSIGNED":
      return `${who} accepted`;
    case "ARRIVED":
      return `${who} arrived`;
    case "HANDED_BACK":
      return d.reason ? `${who} handed it back: ${d.reason}` : `${who} handed it back`;
    case "VOLUNTEER_SILENT":
      return `Lost contact with ${who}. Case reopened`;
    case "NEEDS_ATTENTION":
      return `Flagged: ${ATTENTION[String(d.why)] ?? "needs a look"}`;
    case "RESOLVED":
      return `Closed by ${who}: ${outcomeLabel(d.outcome as Outcome)}`;
    case "CANCELLED":
      return d.note ? `Closed by a coordinator: ${d.note}` : "Closed by a coordinator";
    case "EXPIRED":
      return "Expired. Nobody could be reached";
    default:
      return event.kind;
  }
}
