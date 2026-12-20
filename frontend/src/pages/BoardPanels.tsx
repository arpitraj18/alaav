// The right-hand side of the coordinator board: one case in detail, or the night's results.

import { useState } from "react";
import { api, messageOf } from "../api";
import { Notice } from "../components/parts";
import { clock, plural, span } from "../lib/format";
import { usePolling } from "../lib/hooks";
import { caseHeadline, facts, historyLine, outcomeLabel, priorityReasons } from "../lib/words";
import type { Outcome, Results } from "../types";

const REFRESH_MS = 4000;

export function CasePanel(props: {
  token: string;
  caseId: string;
  names: (volunteerId: string) => string;
  onClose: () => void;
}) {
  const { token, caseId } = props;
  const { data, error, setData } = usePolling(() => api.caseDetail(token, caseId), REFRESH_MS, {
    restartOn: caseId,
  });
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");

  if (!data || data.case.case_id !== caseId) {
    return <p className="quiet">{error ? error.message : "Loading…"}</p>;
  }
  const item = data.case;
  const active = !item.closed_at;
  const known = facts(item);

  async function closeCase() {
    try {
      setData(await api.cancel(token, caseId, reason.trim()));
      setProblem("");
    } catch (failure) {
      setProblem(messageOf(failure));
    }
  }

  return (
    <section className="panel">
      <header className="panel-top">
        <h2>{caseHeadline(item)}</h2>
        <button type="button" className="link" onClick={props.onClose}>
          Back to results
        </button>
      </header>

      <dl className="pairs">
        <dt>Reported</dt>
        <dd>
          {clock(item.opened_at)}, {plural(item.report_count, "report", "reports")}
        </dd>
        {known.length > 0 && (
          <>
            <dt>Noted</dt>
            <dd>{known.join(", ")}</dd>
          </>
        )}
        {item.note && (
          <>
            <dt>Landmark</dt>
            <dd>{item.note}</dd>
          </>
        )}
        <dt>Feels like</dt>
        <dd>
          {item.feels_like_c === null
            ? "Weather unavailable"
            : `${Math.round(item.feels_like_c)} °C`}
        </dd>
        {!active && (
          <>
            <dt>Ended</dt>
            <dd>
              {item.status === "RESOLVED"
                ? outcomeLabel(item.outcome)
                : item.status === "EXPIRED"
                  ? "Expired"
                  : "Closed by a coordinator"}
            </dd>
          </>
        )}
      </dl>

      <h3>
        Priority {item.priority}
        {item.priority_band !== "NORMAL" && `, ${item.priority_band.toLowerCase()}`}
      </h3>
      {priorityReasons(item.priority_reasons).length === 0 ? (
        <p className="quiet">Nothing raises this above an ordinary report.</p>
      ) : (
        <ul className="points">
          {priorityReasons(item.priority_reasons).map((reason) => (
            <li key={reason.label}>
              <span>{reason.label}</span>
              <span>+{reason.points}</span>
            </li>
          ))}
        </ul>
      )}

      <h3>History</h3>
      <ol className="history">
        {data.history.map((event, index) => (
          <li key={index}>
            <time>{clock(event.at)}</time>
            <span>{historyLine(event, props.names)}</span>
          </li>
        ))}
      </ol>

      {active && (
        <details className="hand-back">
          <summary>Close this case</summary>
          <p>For a mistaken or prank report. Any volunteer on it is freed.</p>
          <label className="field">
            <span>Reason</span>
            <input
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              maxLength={200}
            />
          </label>
          <Notice>{problem}</Notice>
          <button type="button" className="button" onClick={closeCase}>
            Close this case
          </button>
        </details>
      )}
    </section>
  );
}

export function ResultsPanel({ results }: { results: Results }) {
  const outcomes = Object.entries(results.by_outcome) as [Outcome, number][];
  return (
    <section className="panel">
      <h2>The last 24 hours</h2>
      {results.closed === 0 ? (
        <p className="quiet">
          No cases have been closed yet. Select a case on the map or in the list to see its history.
        </p>
      ) : (
        <>
          <dl className="tally">
            <dt>Reached by a volunteer</dt>
            <dd>{results.resolved}</dd>
            <dt>Nobody could be reached</dt>
            <dd>{results.expired}</dd>
            <dt>Typical wait for a volunteer</dt>
            <dd>
              {results.median_seconds_to_assign === null
                ? "No data yet"
                : span(results.median_seconds_to_assign)}
            </dd>
            <dt>Typical time to close</dt>
            <dd>
              {results.median_seconds_to_close === null
                ? "No data yet"
                : span(results.median_seconds_to_close)}
            </dd>
          </dl>
          <h3>What happened</h3>
          <ul className="points">
            {outcomes.map(([outcome, count]) => (
              <li key={outcome}>
                <span>{outcomeLabel(outcome)}</span>
                <span>{count}</span>
              </li>
            ))}
          </ul>
          <p className="quiet">"Typical" is the median: half were quicker, half slower.</p>
        </>
      )}
    </section>
  );
}
