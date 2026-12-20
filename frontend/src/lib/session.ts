// What this browser remembers between visits: who is signed in.
// Kept in localStorage so a volunteer who reloads the page stays on shift.

import type { Place } from "../types";

const VOLUNTEER = "alaav.volunteer-token";
const COORDINATOR = "alaav.coordinator-token";

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // private browsing can refuse storage; the app still works for one visit
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // see read()
  }
}

export const session = {
  volunteer: () => read(VOLUNTEER),
  setVolunteer: (token: string | null) => write(VOLUNTEER, token),
  coordinator: () => read(COORDINATOR),
  setCoordinator: (token: string | null) => write(COORDINATOR, token),
};

/** Where maps open before anyone has shared a location. */
export const DEFAULT_PLACE: Place = [
  Number(import.meta.env.VITE_MAP_LAT ?? 25.61),
  Number(import.meta.env.VITE_MAP_LON ?? 85.14),
];

/** A fresh key for one report. A retry of the same report must reuse its key. */
export function newReportKey(): string {
  // crypto.randomUUID needs HTTPS; getRandomValues works everywhere.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function go(path: string): void {
  location.hash = `#/${path}`;
}
