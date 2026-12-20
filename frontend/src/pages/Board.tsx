import { useEffect, useMemo, useState, type FormEvent } from "react";
import { api, messageOf } from "../api";
import { MapView, type Pin, type PinKind } from "../components/MapView";
import { Notice, Screen } from "../components/parts";
import { plural, span } from "../lib/format";
import { useNow, usePolling } from "../lib/hooks";
import { DEFAULT_PLACE, session } from "../lib/session";
import { caseHeadline, facts } from "../lib/words";
import type { Board as BoardData, Case, CaseStatus, Place, Volunteer } from "../types";
import { CasePanel, ResultsPanel } from "./BoardPanels";

const REFRESH_MS = 4000;

const PIN_FOR: Record<CaseStatus, PinKind> = {
  OPEN: "waiting",
  OFFERED: "asked",
  ASSIGNED: "coming",
  ON_SCENE: "helped",
  RESOLVED: "helped",
  CANCELLED: "ended",
  EXPIRED: "ended",
};

export function Board() {
  const [token, setToken] = useState(session.coordinator());

  function signedIn(next: string | null) {
    session.setCoordinator(next);
    setToken(next);
  }

  if (!token) {
    return (
      <Screen>
        <Login onSignedIn={signedIn} />
      </Screen>
    );
  }
  return <Desk token={token} onSignedOut={() => signedIn(null)} />;
}

function Login({ onSignedIn }: { onSignedIn: (token: string) => void }) {
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState("");

  async function signIn(event: FormEvent) {
    event.preventDefault();
    try {
      onSignedIn((await api.coordinatorLogin(code.trim())).token);
    } catch (failure) {
      setProblem(messageOf(failure));
    }
  }

  return (
    <form className="form" onSubmit={signIn}>
      <h1>Coordinator board</h1>
      <p>Every open case, everyone on duty, and how the night is going.</p>
      <label className="field">
        <span>Coordinator code</span>
        <input
          type="password"
          value={code}
          onChange={(event) => setCode(event.target.value)}
          required
          autoComplete="off"
        />
      </label>
      <Notice>{problem}</Notice>
      <button className="button is-primary is-big">Open the board</button>
    </form>
  );
}

function Desk({ token, onSignedOut }: { token: string; onSignedOut: () => void }) {
  const { data: board, error } = usePolling(() => api.board(token), REFRESH_MS);
  const [selected, setSelected] = useState<string | null>(null);

  // Open the map on the first activity we hear about, then leave the view alone.
  const [centre, setCentre] = useState<Place | null>(null);
  useEffect(() => {
    if (!centre && board) setCentre(firstPlace(board));
  }, [board, centre]);

  useEffect(() => {
    if (error?.status === 401 || error?.status === 403) onSignedOut(); // the session ended
  }, [error, onSignedOut]);

  const names = useMemo(() => {
    const byId = new Map((board?.volunteers ?? []).map((v) => [v.volunteer_id, v.name]));
    return (id: string) => byId.get(id) ?? "A volunteer";
  }, [board]);

  const { pins, links } = useMemo(() => drawing(board, selected), [board, selected]);

  return (
    <div className="desk">
      <header className="desk-top">
        <a className="wordmark" href="#/" aria-label="Alaav, home">
          <span lang="hi">अलाव</span>
        </a>
        <p className="desk-summary">{board ? summary(board) : "Loading…"}</p>
        <button type="button" className="button is-quiet" onClick={onSignedOut}>
          Sign out
        </button>
      </header>

      {error && error.status !== 401 && (
        <Notice tone="info">No connection. Showing the last we heard.</Notice>
      )}

      <aside className="desk-list" aria-label="Open cases and volunteers">
        <h2>Open cases</h2>
        {board && board.cases.length === 0 && <p className="quiet">Nobody is waiting.</p>}
        <ul className="rows">
          {board?.cases.map((item) => (
            <li key={item.case_id}>
              <CaseRow
                item={item}
                names={names}
                selected={item.case_id === selected}
                onSelect={setSelected}
              />
            </li>
          ))}
        </ul>

        <h2>On duty</h2>
        {board && board.volunteers.length === 0 && (
          <p className="quiet">No volunteers are on duty.</p>
        )}
        <ul className="rows">
          {board?.volunteers.map((volunteer) => (
            <li key={volunteer.volunteer_id}>
              <VolunteerRow volunteer={volunteer} />
            </li>
          ))}
        </ul>
      </aside>

      <div className="desk-map">
        <MapView
          label="Map of open cases and volunteers"
          centre={centre ?? DEFAULT_PLACE}
          zoom={14}
          pins={pins}
          links={links}
          onPinClick={(id) => id.startsWith("case-") && setSelected(id)}
          recentreOn={centre?.join()}
        />
        <Legend />
      </div>

      <aside className="desk-side" aria-label="Details">
        {selected ? (
          <CasePanel
            token={token}
            caseId={selected}
            names={names}
            onClose={() => setSelected(null)}
          />
        ) : (
          board && <ResultsPanel results={board.last_24_hours} />
        )}
      </aside>
    </div>
  );
}

function CaseRow(props: {
  item: Case;
  names: (id: string) => string;
  selected: boolean;
  onSelect: (caseId: string) => void;
}) {
  const { item, names } = props;
  const now = useNow();
  const who = item.assigned_volunteer ? names(item.assigned_volunteer) : "";
  const state: Record<string, string> = {
    OPEN: item.offer_round ? "Nobody answered yet" : "Looking for a volunteer",
    OFFERED: `Asked ${item.offered_to.length}, round ${item.offer_round}`,
    ASSIGNED: `${who} is on the way`,
    ON_SCENE: `${who} is there`,
  };
  const details = [...(item.priority_band === "URGENT" ? ["Urgent"] : []), ...facts(item)];

  return (
    <button
      type="button"
      className={props.selected ? "row is-selected" : "row"}
      onClick={() => props.onSelect(item.case_id)}
      aria-pressed={props.selected}
    >
      <span
        className={`pin pin-${PIN_FOR[item.status]}${item.priority_band === "URGENT" ? " is-urgent" : ""}`}
        aria-hidden="true"
      />
      <span className="row-main">
        <strong>{caseHeadline(item)}</strong>
        <span>{state[item.status]}</span>
        {details.length > 0 && <span className="row-facts">{details.join(", ")}</span>}
        {item.needs_attention && <span className="row-flag">Needs your attention</span>}
      </span>
      <time>{span(now - item.opened_at)}</time>
    </button>
  );
}

function VolunteerRow({ volunteer }: { volunteer: Volunteer }) {
  const now = useNow();
  const quietFor = volunteer.last_seen ? now - volunteer.last_seen : null;
  return (
    <div className="row is-plain">
      <span
        className={`pin pin-${volunteer.status === "BUSY" ? "volunteer-busy" : "volunteer"}`}
        aria-hidden="true"
      />
      <span className="row-main">
        <strong>{volunteer.name}</strong>
        <span>
          {volunteer.status === "BUSY" ? "On a case" : "Free"},{" "}
          {plural(volunteer.blankets, "blanket", "blankets")}
        </span>
      </span>
      <time>{quietFor === null ? "" : quietFor < 60 ? "now" : `${span(quietFor)} ago`}</time>
    </div>
  );
}

function Legend() {
  const items: [PinKind, string][] = [
    ["waiting", "Waiting"],
    ["asked", "Volunteers asked"],
    ["coming", "Volunteer on the way"],
    ["helped", "Helped"],
    ["volunteer", "Volunteer"],
  ];
  return (
    <ul className="legend">
      {items.map(([kind, label]) => (
        <li key={kind}>
          <span className={`pin pin-${kind}`} aria-hidden="true" />
          {label}
        </li>
      ))}
    </ul>
  );
}

function summary(board: BoardData): string {
  const waiting = board.cases.filter((c) => c.status === "OPEN" || c.status === "OFFERED").length;
  const inHand = board.cases.length - waiting;
  return [
    `${waiting} waiting`,
    `${inHand} in hand`,
    `${board.last_24_hours.resolved} helped in the last 24 hours`,
    `${plural(board.volunteers.length, "volunteer", "volunteers")} on duty`,
  ].join(", ");
}

function firstPlace(board: BoardData | null): Place | null {
  const first = board?.cases[0] ?? board?.volunteers.find((v) => v.lat != null);
  return first && first.lat != null && first.lon != null ? [first.lat, first.lon] : null;
}

/** Everything the map shows: closed cases underneath, open cases, then people. */
function drawing(board: BoardData | null, selected: string | null) {
  const pins: Pin[] = [];
  const links: [Place, Place][] = [];
  if (!board) return { pins, links };

  for (const closed of board.closed) {
    const helped =
      closed.status === "RESOLVED" &&
      closed.outcome !== "NOT_FOUND" &&
      closed.outcome !== "DUPLICATE";
    pins.push({
      id: `closed-${closed.case_id}`,
      at: [closed.lat, closed.lon],
      kind: helped ? "helped" : "ended",
    });
  }
  for (const item of board.cases) {
    pins.push({
      id: item.case_id,
      at: [item.lat, item.lon],
      kind: PIN_FOR[item.status],
      urgent: item.priority_band === "URGENT",
      selected: item.case_id === selected,
      title: caseHeadline(item),
    });
  }
  for (const volunteer of board.volunteers) {
    if (volunteer.lat == null || volunteer.lon == null) continue;
    const at: Place = [volunteer.lat, volunteer.lon];
    pins.push({
      id: volunteer.volunteer_id,
      at,
      kind: volunteer.status === "BUSY" ? "volunteer-busy" : "volunteer",
      title: volunteer.name,
    });
    const holding = board.cases.find(
      (c) => c.case_id === volunteer.current_case && c.status === "ASSIGNED",
    );
    if (holding) links.push([at, [holding.lat, holding.lon]]);
  }
  return { pins, links };
}
