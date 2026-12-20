// Small pieces used on more than one screen.

import { useRef, useState, type ReactNode } from "react";
import { clock, span } from "../lib/format";
import { useNow } from "../lib/hooks";
import type { Place } from "../types";
import { MapView } from "./MapView";

/**
 * The frame around every screen: the name, the way to the other sections,
 * the content, and the small print. `wide` lets a screen use a laptop's width.
 */
export function Screen({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className={wide ? "screen is-wide" : "screen"}>
      <header className="screen-top">
        <a className="wordmark" href="#/" aria-label="Alaav, home">
          <span lang="hi">अलाव</span>
        </a>
        <nav className="site-nav" aria-label="Sections">
          <a href="#/report">Report</a>
          <a href="#/volunteer">Volunteer</a>
          <a href="#/board">Coordinator</a>
          <a href="#/proof">Try to break it</a>
        </nav>
      </header>
      <main>{children}</main>
      <footer className="small-print">
        <p>Alaav is not an emergency service. In an emergency, call 112.</p>
        <p>
          Weather by <a href="https://open-meteo.com/">Open-Meteo</a> (CC BY 4.0). Maps ©
          OpenStreetMap contributors.
        </p>
      </footer>
    </div>
  );
}

/** A message that something went wrong, or that the person should know something. */
export function Notice({
  children,
  tone = "problem",
}: {
  children: ReactNode;
  tone?: "problem" | "info";
}) {
  if (!children) return null;
  return (
    <p className={`notice is-${tone}`} role={tone === "problem" ? "alert" : "status"}>
      {children}
    </p>
  );
}

/** A number with minus and plus buttons big enough for a gloved thumb. */
export function Stepper(props: {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
}) {
  const { label, value, min, max, onChange } = props;
  return (
    <div className="stepper">
      <span className="stepper-label">{label}</span>
      <div className="stepper-controls">
        <button
          type="button"
          onClick={() => onChange(value - 1)}
          disabled={value <= min}
          aria-label={`Fewer: ${label}`}
        >
          −
        </button>
        <output aria-live="polite">{value}</output>
        <button
          type="button"
          onClick={() => onChange(value + 1)}
          disabled={value >= max}
          aria-label={`More: ${label}`}
        >
          +
        </button>
      </div>
    </div>
  );
}

/** A yes/no choice as a full-width row. */
export function Check(props: {
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={props.checked}
        onChange={(event) => props.onChange(event.target.checked)}
      />
      <span>
        {props.label}
        {props.hint && <small>{props.hint}</small>}
      </span>
    </label>
  );
}

/** A map with one pin the person can place by tapping, or by sharing their location. */
export function PlacePicker(props: {
  value: Place;
  onChange: (place: Place) => void;
  hint: string;
}) {
  const [finding, setFinding] = useState(false);
  const [problem, setProblem] = useState("");
  const [recentre, setRecentre] = useState(0);

  function useMyLocation() {
    if (!navigator.geolocation) {
      setProblem("This device can't share its location. Tap the map to place the pin.");
      return;
    }
    setFinding(true);
    navigator.geolocation.getCurrentPosition(
      (found) => {
        props.onChange([found.coords.latitude, found.coords.longitude]);
        setRecentre((count) => count + 1);
        setFinding(false);
        setProblem("");
      },
      () => {
        setFinding(false);
        setProblem("Couldn't get your location. Tap the map to place the pin.");
      },
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  }

  return (
    <div className="picker">
      <MapView
        label="Map. Tap to place the pin."
        centre={props.value}
        zoom={16}
        pins={[{ id: "place", at: props.value, kind: "place" }]}
        onPick={props.onChange}
        recentreOn={recentre}
      />
      <div className="picker-bar">
        <button
          type="button"
          className="button is-quiet"
          onClick={useMyLocation}
          disabled={finding}
        >
          {finding ? "Finding you…" : "Use my location"}
        </button>
        <p className={problem ? "hint is-problem" : "hint"}>{problem || props.hint}</p>
      </div>
    </div>
  );
}

export interface RailStep {
  title: string;
  detail?: string;
  at?: number | null;
  /** done: it happened. now: it is happening. later: not yet. */
  state: "done" | "now" | "later";
  /** True while nobody has reached them yet. Cold steps are blue, the rest amber. */
  cold?: boolean;
}

/**
 * The steps of a case, top to bottom, on a line that turns from cold to warm.
 * It is a real sequence: each step happens after the one above it.
 */
export function Rail({ steps }: { steps: RailStep[] }) {
  return (
    <ol className="rail">
      {steps.map((step, index) => (
        <li key={index} className={`rail-step is-${step.state}${step.cold ? " is-cold" : ""}`}>
          <span className="rail-node" aria-hidden="true" />
          <div>
            <p className="rail-title">{step.title}</p>
            {step.detail && <p className="rail-detail">{step.detail}</p>}
          </div>
          {step.at ? <time>{clock(step.at)}</time> : null}
        </li>
      ))}
    </ol>
  );
}

/** A bar that empties as an offer's time runs out. */
export function Countdown({ until }: { until: number }) {
  const now = useNow();
  const left = Math.max(0, until - now);
  // The first time we see the offer, remember how long it had, to scale the bar.
  const whole = useRef(Math.max(left, 1));
  return (
    <div className="countdown">
      <div
        className="countdown-bar"
        style={{ width: `${Math.min(100, (left / whole.current) * 100)}%` }}
      />
      <span>{left > 0 ? `${span(left)} to answer` : "Time's up"}</span>
    </div>
  );
}
