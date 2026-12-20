import { useRef, useState, type FormEvent } from "react";
import { api, messageOf } from "../api";
import { Check, Notice, PlacePicker, Screen, Stepper } from "../components/parts";
import { usePolling } from "../lib/hooks";
import { DEFAULT_PLACE, go, newReportKey } from "../lib/session";
import type { Place } from "../types";

const MAX_NOTE = 280;
const STATUS_MS = 30_000;

export function Report() {
  const [place, setPlace] = useState<Place>(DEFAULT_PLACE);
  const [placed, setPlaced] = useState(false); // has the person put the pin somewhere?
  const [people, setPeople] = useState(1);
  const [unresponsive, setUnresponsive] = useState(false);
  const [child, setChild] = useState(false);
  const [elderly, setElderly] = useState(false);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState("");
  const { data: status } = usePolling(() => api.status(), STATUS_MS);

  // One key for this report. If sending fails and the person tries again, the
  // same key goes out, so the server can never count the report twice.
  const key = useRef(newReportKey());

  async function send(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setProblem("");
    try {
      const receipt = await api.report({
        client_key: key.current,
        lat: place[0],
        lon: place[1],
        people_count: people,
        unresponsive,
        child,
        elderly,
        note: note.trim(),
      });
      go(`track/${receipt.tracking_token}${receipt.merged ? "/joined" : ""}`);
    } catch (failure) {
      setProblem(`${messageOf(failure)} Your report has not been lost; send it again.`);
      setSending(false);
    }
  }

  return (
    <Screen wide>
      {/* On a laptop the map sits beside the questions; on a phone it comes first. */}
      <form className="split" onSubmit={send}>
        <div className="split-map">
          <h1>Where are they?</h1>
          <PlacePicker
            value={place}
            onChange={(next) => {
              setPlace(next);
              setPlaced(true);
            }}
            hint={placed ? "Tap the map to move the pin." : "Tap the map where they are."}
          />
        </div>

        <div className="split-side form">
          <p className="urgent-line">
            Do they need urgent medical help? <a href="tel:112">Call 112</a> first.
          </p>
          {status?.volunteers_on_duty === 0 && (
            <Notice tone="info">
              No volunteers are on duty right now. Send the report anyway. It waits for the next
              volunteer who comes on.
            </Notice>
          )}

          <Stepper label="How many people" value={people} min={1} max={20} onChange={setPeople} />

          <fieldset>
            <legend>Anything a volunteer should know</legend>
            <Check
              label="They are not responding"
              hint="Not moving or not answering"
              checked={unresponsive}
              onChange={setUnresponsive}
            />
            {unresponsive && (
              <Notice>
                Call 112 now. Then send this report so a volunteer comes as well.{" "}
                <a href="tel:112">Call 112</a>
              </Notice>
            )}
            <Check label="A child" checked={child} onChange={setChild} />
            <Check label="An elderly person" checked={elderly} onChange={setElderly} />
          </fieldset>

          <label className="field">
            <span>A landmark, if it helps</span>
            <textarea
              rows={2}
              maxLength={MAX_NOTE}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder="Under the flyover, next to the tea stall"
            />
            <small>Describe the place, not the person. Please don't take a photo.</small>
          </label>

          <Notice>{problem}</Notice>

          <div className="action-bar">
            <button className="button is-primary is-big" disabled={!placed || sending}>
              {sending ? "Sending…" : "Send report"}
            </button>
            <p className="hint">
              {placed
                ? "The nearest volunteers on duty are asked. You get a link to follow what happens."
                : "Place the pin on the map first."}
            </p>
          </div>
        </div>
      </form>
    </Screen>
  );
}
