import { useState } from "react";
import { ApiError, api, messageOf } from "../api";
import { Notice, Screen } from "../components/parts";
import { clock } from "../lib/format";
import type { StormResult } from "../types";

/**
 * A page that runs the contention test on the live backend and shows what it found.
 * Anyone can press the button; the test works in its own sandbox and cleans up.
 */
export function Proof() {
  const [result, setResult] = useState<StormResult | null>(null);
  const [running, setRunning] = useState(false);
  const [problem, setProblem] = useState("");

  async function run() {
    setRunning(true);
    setProblem("");
    try {
      setResult(await api.runStorm());
    } catch (failure) {
      const tooSoon = failure instanceof ApiError && failure.status === 429;
      setProblem(
        tooSoon ? "A test ran a moment ago. Wait 20 seconds and try again." : messageOf(failure),
      );
    }
    setRunning(false);
  }

  return (
    <Screen wide>
      <section className="split">
        <div className="split-side proof">
          <h1>Try to break it</h1>
          <p>
            A dispatch system fails when two things happen at the same instant. This button makes
            that happen on purpose, on the live database, and then checks what is stored.
          </p>
          <ul className="plain-list">
            <li>30 people report the same spot at once.</li>
            <li>One report is sent 20 times at once, as a bad connection might.</li>
            <li>40 volunteers accept the same case at once.</li>
          </ul>

          <button
            type="button"
            className="button is-primary is-big"
            onClick={run}
            disabled={running}
          >
            {running ? "Running on the live database…" : "Run the test"}
          </button>
          <Notice>{problem}</Notice>
          <p className="quiet">
            The test uses its own sandbox, so it cannot touch real reports or volunteers, and it
            deletes what it made. The time shown is how long this run took, not a benchmark.
          </p>
        </div>

        <div className="proof-result">
          {result ? (
            <Verdict result={result} />
          ) : (
            <p className="quiet">
              {running
                ? "Reports and volunteers are racing each other now."
                : "The result appears here."}
            </p>
          )}
        </div>
      </section>
    </Screen>
  );
}

function Verdict({ result }: { result: StormResult }) {
  const { reports, accepts } = result;
  const retried = reports.asked_to_retry + accepts.asked_to_retry;
  return (
    <div className={result.passed ? "verdict is-held" : "verdict is-broken"} aria-live="polite">
      <h2>{result.passed ? "Everything held." : "Something broke."}</h2>
      <dl className="tally">
        <dt>
          Cases opened by {reports.sent_at_once + reports.same_report_retried + 1} reports of one
          spot
        </dt>
        <dd>{reports.cases_created}</dd>
        <dt>Reports counted (expected {reports.reports_expected})</dt>
        <dd>{reports.reports_counted_by_case}</dd>
        <dt>Volunteers who got the case, of {accepts.volunteers_accepting_at_once} accepting</dt>
        <dd>{accepts.volunteers_holding_the_case}</dd>
        <dt>Told someone else had it</dt>
        <dd>{accepts.told_already_taken}</dd>
        <dt>Offers left behind</dt>
        <dd>{accepts.leftover_offers}</dd>
        <dt>Unexpected errors</dt>
        <dd>{accepts.unexpected_errors}</dd>
      </dl>
      {retried > 0 && (
        <p className="quiet">
          {retried} callers were asked to try again after losing the race to write several times.
          Nothing was changed for them, which is the correct result.
        </p>
      )}
      <p className="quiet">
        Ran at {clock(result.ran_at)} and took {(result.elapsed_ms / 1000).toFixed(1)} s.
      </p>
      <details>
        <summary>The full result</summary>
        <pre>{JSON.stringify(result, null, 2)}</pre>
      </details>
    </div>
  );
}
