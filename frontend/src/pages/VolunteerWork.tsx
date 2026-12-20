// What a volunteer on duty works with: offers to answer, and the one case they hold.

import { useState } from "react";
import { MapView } from "../components/MapView";
import { Countdown, Stepper } from "../components/parts";
import { distance, metresBetween } from "../lib/format";
import { OUTCOME_CHOICES, caseHeadline, facts } from "../lib/words";
import type { Case, Offer, Outcome, Place, Volunteer } from "../types";

export function Offers(props: {
  offers: Offer[];
  onAccept: (caseId: string) => void;
  onDecline: (caseId: string) => void;
}) {
  if (props.offers.length === 0) {
    return (
      <div className="waiting">
        <span className="waiting-dot" aria-hidden="true" />
        <h1>No one needs you right now.</h1>
        <p>Keep this page open. The next case near you will appear here.</p>
      </div>
    );
  }
  return (
    <ul className="offers">
      {props.offers.map((offer) => (
        <li
          key={offer.case_id}
          className={offer.priority_band === "URGENT" ? "offer is-urgent" : "offer"}
        >
          <h1>{caseHeadline(offer)}</h1>
          <p className="offer-distance">{distance(offer.distance_m)} from you</p>
          <FactList item={offer} urgent={offer.priority_band === "URGENT"} />
          {offer.note && <p className="note">{offer.note}</p>}
          <Countdown until={offer.expires_at} />
          <div className="pair">
            <button
              type="button"
              className="button is-primary is-big"
              onClick={() => props.onAccept(offer.case_id)}
            >
              I'll go
            </button>
            <button
              type="button"
              className="button is-big"
              onClick={() => props.onDecline(offer.case_id)}
            >
              Can't go
            </button>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function CurrentCase(props: {
  current: Case;
  me: Volunteer;
  here: Place;
  onMoved: (place: Place) => void;
  onArrive: (caseId: string) => void;
  onResolve: (caseId: string, outcome: Outcome, blanketsGiven: number, note: string) => void;
  onHandBack: (caseId: string, reason: string) => void;
}) {
  const { current, me, here } = props;
  const there: Place = [current.lat, current.lon];
  const onScene = current.status === "ON_SCENE";
  const directions = `https://www.google.com/maps/dir/?api=1&destination=${current.lat},${current.lon}`;

  return (
    <div className="case">
      <h1>
        {onScene
          ? "You're with them."
          : `You're going. ${distance(metresBetween(here, there))} to go.`}
      </h1>
      <FactList item={current} urgent={current.priority_band === "URGENT"} />
      {current.note && <p className="note">{current.note}</p>}

      <MapView
        label="Map of the case and your position. Tap to correct your position."
        centre={there}
        pins={[
          { id: "case", at: there, kind: onScene ? "helped" : "coming" },
          { id: "me", at: here, kind: "me" },
        ]}
        links={onScene ? [] : [[here, there]]}
        onPick={props.onMoved}
      />

      {onScene ? (
        <CloseCase
          blanketsCarried={me.blankets}
          onClose={(...answer) => props.onResolve(current.case_id, ...answer)}
        />
      ) : (
        <div className="stack">
          <button
            type="button"
            className="button is-primary is-big"
            onClick={() => props.onArrive(current.case_id)}
          >
            I've arrived
          </button>
          <a className="button is-big" href={directions} target="_blank" rel="noreferrer">
            Open directions
          </a>
        </div>
      )}

      <HandBack onHandBack={(reason) => props.onHandBack(current.case_id, reason)} />
    </div>
  );
}

function FactList({ item, urgent }: { item: Parameters<typeof facts>[0]; urgent: boolean }) {
  const list = [...(urgent ? ["Urgent"] : []), ...facts(item)];
  if (list.length === 0) return null;
  return (
    <ul className="facts">
      {list.map((fact) => (
        <li
          key={fact}
          className={fact === "Urgent" || fact === "Not responding" ? "is-urgent" : undefined}
        >
          {fact}
        </li>
      ))}
    </ul>
  );
}

function CloseCase(props: {
  blanketsCarried: number;
  onClose: (outcome: Outcome, blanketsGiven: number, note: string) => void;
}) {
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [blankets, setBlankets] = useState(Math.min(1, props.blanketsCarried));
  const [note, setNote] = useState("");
  const giving = outcome === "BLANKET_GIVEN" ? blankets : 0;

  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        if (outcome) props.onClose(outcome, giving, note.trim());
      }}
    >
      <fieldset>
        <legend>What happened?</legend>
        {OUTCOME_CHOICES.map((choice) => (
          <label key={choice.value} className="check">
            <input
              type="radio"
              name="outcome"
              checked={outcome === choice.value}
              onChange={() => setOutcome(choice.value)}
            />
            <span>{choice.label}</span>
          </label>
        ))}
      </fieldset>
      {outcome === "BLANKET_GIVEN" && (
        <Stepper
          label="Blankets given"
          value={blankets}
          min={0}
          max={props.blanketsCarried}
          onChange={setBlankets}
        />
      )}
      <label className="field">
        <span>Anything the coordinator should know</span>
        <input value={note} onChange={(event) => setNote(event.target.value)} maxLength={200} />
      </label>
      <button className="button is-primary is-big" disabled={!outcome}>
        Close case
      </button>
    </form>
  );
}

function HandBack({ onHandBack }: { onHandBack: (reason: string) => void }) {
  const [reason, setReason] = useState("");
  return (
    <details className="hand-back">
      <summary>I can't continue</summary>
      <p>The case goes to another volunteer. You stay on duty.</p>
      <label className="field">
        <span>Why (optional)</span>
        <input value={reason} onChange={(event) => setReason(event.target.value)} maxLength={200} />
      </label>
      <button type="button" className="button" onClick={() => onHandBack(reason.trim())}>
        Hand the case back
      </button>
    </details>
  );
}
