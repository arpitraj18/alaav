import { useState } from "react";
import { api } from "../api";
import { Notice, Rail, Screen, type RailStep } from "../components/parts";
import { distance, plural } from "../lib/format";
import { usePolling } from "../lib/hooks";
import { OUTCOME_FOR_REPORTER } from "../lib/words";
import type { Tracking } from "../types";

const REFRESH_MS = 5000;

/** The page a reporter lands on after sending, and can come back to. */
export function Track({ token, joined }: { token: string; joined: boolean }) {
  const { data: tracking, error } = usePolling(() => api.track(token), REFRESH_MS);
  const [copied, setCopied] = useState(false);

  if (error?.status === 404) {
    return (
      <Screen>
        <h1>We can't find that report</h1>
        <p>
          The link may be mistyped, or the report is more than 45 days old and has been deleted.
        </p>
        <a className="button" href="#/report">
          Report someone in the cold
        </a>
      </Screen>
    );
  }

  async function copyLink() {
    await navigator.clipboard?.writeText(location.href).catch(() => {});
    setCopied(true);
  }

  return (
    <Screen>
      {!tracking ? (
        <p className="quiet">{error ? error.message : "Loading your report…"}</p>
      ) : (
        <section className={`track is-${warmth(tracking)}`}>
          <p className="track-lead">
            {joined ? "Someone had already reported this." : "Report sent."}
          </p>
          <h1>{headline(tracking)}</h1>
          <Rail steps={steps(tracking)} />
          {error && (
            <Notice tone="info">Can't refresh right now. Showing the last we heard.</Notice>
          )}
          <p className="quiet">
            This page updates by itself. Keep the link to check later.{" "}
            <button type="button" className="link" onClick={copyLink}>
              {copied ? "Link copied" : "Copy link"}
            </button>
          </p>
          <a className="button" href="#/report">
            Report someone else
          </a>
        </section>
      )}
    </Screen>
  );
}

/** Cold while nobody has it, warming once a volunteer does, warm when help has arrived. */
function warmth(t: Tracking): "cold" | "warming" | "warm" | "over" {
  if (t.status === "OPEN" || t.status === "OFFERED") return "cold";
  if (t.status === "ASSIGNED") return "warming";
  if (t.status === "ON_SCENE" || t.status === "RESOLVED") return "warm";
  return "over";
}

function headline(t: Tracking): string {
  const name = t.volunteer?.first_name ?? "A volunteer";
  switch (t.status) {
    case "OPEN":
    case "OFFERED":
      return "Looking for a volunteer nearby.";
    case "ASSIGNED":
      return `${name} is on the way.`;
    case "ON_SCENE":
      return `${name} is with them now.`;
    case "RESOLVED":
      return t.outcome ? OUTCOME_FOR_REPORTER[t.outcome] : "A volunteer has closed this report.";
    case "EXPIRED":
      return "No volunteer could be reached in time.";
    case "CANCELLED":
      return "A coordinator closed this report.";
  }
}

function steps(t: Tracking): RailStep[] {
  const name = t.volunteer?.first_name ?? "A volunteer";
  const searching = t.status === "OPEN" || t.status === "OFFERED";
  const ended = t.status === "EXPIRED" || t.status === "CANCELLED";
  const far = t.volunteer?.distance_m;

  const reported: RailStep = {
    title: "Report received",
    detail:
      t.report_count > 1
        ? `${plural(t.report_count, "person has", "people have")} reported this.`
        : undefined,
    at: t.opened_at,
    state: "done",
    cold: true,
  };

  const volunteer: RailStep = searching
    ? {
        title: "Finding a volunteer",
        detail: "We ask the nearest first, then look further out.",
        state: "now",
        cold: true,
      }
    : t.assigned_at
      ? {
          title: t.status === "ASSIGNED" ? `${name} is on the way` : "A volunteer accepted",
          detail:
            t.status === "ASSIGNED" && far != null ? `About ${distance(far)} away.` : undefined,
          at: t.assigned_at,
          state: t.status === "ASSIGNED" ? "now" : "done",
        }
      : { title: "Finding a volunteer", state: "later" };

  const arrival: RailStep =
    t.status === "ON_SCENE"
      ? { title: `${name} is with them`, at: t.arrived_at, state: "now" }
      : t.status === "RESOLVED"
        ? { title: "A volunteer got there", at: t.arrived_at, state: "done" }
        : { title: "Volunteer arrives", state: "later" };

  const end: RailStep =
    t.status === "RESOLVED"
      ? {
          title: t.outcome ? OUTCOME_FOR_REPORTER[t.outcome] : "Closed",
          at: t.closed_at,
          state: "done",
        }
      : ended
        ? {
            title: headline(t),
            detail:
              t.status === "EXPIRED" ? "If they still need help, please report again." : undefined,
            at: t.closed_at,
            state: "now",
          }
        : { title: "What happened", detail: "You'll see it here.", state: "later" };

  return [reported, volunteer, arrival, end];
}
