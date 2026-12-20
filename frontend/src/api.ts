// Every call the app makes to the backend, in one place.

import type {
  Board,
  CaseDetail,
  Inbox,
  NewReport,
  PublicStatus,
  Outcome,
  Place,
  StormResult,
  Tracking,
} from "./types";

const BASE = (import.meta.env.VITE_API_URL ?? "http://localhost:8787").replace(/\/$/, "");

/** A refusal from the server, or a failure to reach it. `message` is written for people. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

export function messageOf(problem: unknown): string {
  return problem instanceof ApiError ? problem.message : "Something went wrong. Try again.";
}

async function call<T>(method: string, path: string, body?: unknown, token?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["content-type"] = "application/json";
  if (token) headers["authorization"] = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline", "Can't reach Alaav. Check your connection and try again.");
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(
      response.status,
      data.error ?? "error",
      data.message ?? "Something went wrong. Try again.",
    );
  }
  return data as T;
}

const at = ([lat, lon]: Place) => ({ lat, lon });

export const api = {
  // Anyone
  report: (report: NewReport) =>
    call<{ tracking_token: string; merged: boolean }>("POST", "/reports", report),
  track: (trackingToken: string) => call<Tracking>("GET", `/track/${trackingToken}`),
  status: () => call<PublicStatus>("GET", "/status"),
  runStorm: () => call<StormResult>("POST", "/sandbox/storm"),

  // Volunteers
  join: (name: string, joinCode: string) =>
    call<{ volunteer_id: string; token: string }>("POST", "/volunteers/join", {
      name,
      join_code: joinCode,
    }),
  inbox: (token: string) => call<Inbox>("GET", "/me/inbox", undefined, token),
  goOnDuty: (token: string, place: Place, blankets: number) =>
    call<Inbox>("POST", "/me/duty", { on: true, ...at(place), blankets }, token),
  goOffDuty: (token: string) => call<Inbox>("POST", "/me/duty", { on: false }, token),
  sendLocation: (token: string, place: Place) =>
    call<{ ok: true }>("PUT", "/me/location", at(place), token),
  accept: (token: string, caseId: string) =>
    call<Inbox>("POST", `/cases/${caseId}/accept`, undefined, token),
  decline: (token: string, caseId: string) =>
    call<Inbox>("POST", `/cases/${caseId}/decline`, undefined, token),
  arrive: (token: string, caseId: string) =>
    call<Inbox>("POST", `/cases/${caseId}/arrive`, undefined, token),
  resolve: (token: string, caseId: string, outcome: Outcome, blanketsGiven: number, note: string) =>
    call<Inbox>(
      "POST",
      `/cases/${caseId}/resolve`,
      { outcome, blankets_given: blanketsGiven, note },
      token,
    ),
  handBack: (token: string, caseId: string, reason: string) =>
    call<Inbox>("POST", `/cases/${caseId}/hand-back`, { reason }, token),

  // Coordinators
  coordinatorLogin: (code: string) =>
    call<{ token: string }>("POST", "/coordinator/login", { code }),
  board: (token: string) => call<Board>("GET", "/board", undefined, token),
  caseDetail: (token: string, caseId: string) =>
    call<CaseDetail>("GET", `/cases/${caseId}`, undefined, token),
  cancel: (token: string, caseId: string, reason: string) =>
    call<CaseDetail>("POST", `/cases/${caseId}/cancel`, { reason }, token),
};
