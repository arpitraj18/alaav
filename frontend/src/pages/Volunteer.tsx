import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, messageOf } from "../api";
import { MapView, type Pin } from "../components/MapView";
import { Notice, PlacePicker, Screen, Stepper } from "../components/parts";
import { plural } from "../lib/format";
import { useAwakeScreen, usePolling } from "../lib/hooks";
import { DEFAULT_PLACE, session } from "../lib/session";
import type { Inbox, Place } from "../types";
import { CurrentCase, Offers } from "./VolunteerWork";

const INBOX_MS = 4000;
const PING_MS = 20_000;

export function Volunteer() {
  const [token, setToken] = useState(session.volunteer());

  function signedIn(next: string | null) {
    session.setVolunteer(next);
    setToken(next);
  }

  return (
    <Screen wide>
      {token ? (
        <Shift token={token} onSignedOut={() => signedIn(null)} />
      ) : (
        <Join onJoined={signedIn} />
      )}
    </Screen>
  );
}

function Join({ onJoined }: { onJoined: (token: string) => void }) {
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState("");
  const [joining, setJoining] = useState(false);

  async function join(event: FormEvent) {
    event.preventDefault();
    setJoining(true);
    try {
      onJoined((await api.join(name.trim(), code.trim())).token);
    } catch (failure) {
      setProblem(messageOf(failure));
      setJoining(false);
    }
  }

  return (
    <form className="form is-narrow" onSubmit={join}>
      <h1>Join tonight's volunteers</h1>
      <p>Your coordinator has the join code. People who report will see only your first name.</p>
      <label className="field">
        <span>Your name</span>
        <input
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={40}
          required
          autoComplete="name"
        />
      </label>
      <label className="field">
        <span>Join code</span>
        <input
          value={code}
          onChange={(event) => setCode(event.target.value)}
          required
          autoCapitalize="none"
          autoComplete="off"
        />
      </label>
      <Notice>{problem}</Notice>
      <button className="button is-primary is-big" disabled={joining}>
        {joining ? "Joining…" : "Join"}
      </button>
    </form>
  );
}

/** Everything a signed-in volunteer sees: start a shift, wait for offers, work a case. */
function Shift({ token, onSignedOut }: { token: string; onSignedOut: () => void }) {
  const { data: inbox, error, setData, refresh } = usePolling(() => api.inbox(token), INBOX_MS);
  const [place, setPlace] = useState<Place | null>(null);
  const [notice, setNotice] = useState("");

  const me = inbox?.me;
  const onDuty = me !== undefined && me.status !== "OFF_DUTY";
  const here: Place =
    place ?? (me?.lat != null && me.lon != null ? [me.lat, me.lon] : DEFAULT_PLACE);

  useAwakeScreen(onDuty);

  // While on duty, follow the phone's GPS if it will tell us.
  useEffect(() => {
    if (!onDuty || !navigator.geolocation) return;
    const watch = navigator.geolocation.watchPosition(
      (found) => setPlace([found.coords.latitude, found.coords.longitude]),
      () => {}, // refused or unavailable: the volunteer can tap the map instead
      { enableHighAccuracy: true, maximumAge: 10_000 },
    );
    return () => navigator.geolocation.clearWatch(watch);
  }, [onDuty]);

  // Tell the server where we are, regularly. This is also how it knows we are still here.
  const latestPlace = useRef(here);
  latestPlace.current = here;
  useEffect(() => {
    if (!onDuty) return;
    const ping = () => void api.sendLocation(token, latestPlace.current).catch(() => {});
    const timer = setInterval(ping, PING_MS);
    return () => clearInterval(timer);
  }, [onDuty, token]);

  useEffect(() => {
    if (error?.status === 401) onSignedOut(); // the session ended
  }, [error, onSignedOut]);

  /** Run an action that answers with a fresh inbox, and show it. */
  async function act(action: () => Promise<Inbox>) {
    try {
      setData(await action());
      setNotice("");
    } catch (failure) {
      setNotice(messageOf(failure));
      void refresh();
    }
  }

  function movedTo(next: Place) {
    setPlace(next);
    void api.sendLocation(token, next).catch(() => {});
  }

  if (!inbox || !me) {
    return <p className="quiet">{error ? error.message : "Loading…"}</p>;
  }

  if (!onDuty) {
    return (
      <StartShift
        name={me.name}
        start={here}
        onStart={(at, blankets) => {
          setPlace(at);
          return act(() => api.goOnDuty(token, at, blankets));
        }}
        notice={notice}
        onSignOut={onSignedOut}
      />
    );
  }

  return (
    <section className="shift">
      <header className="shift-bar">
        <p>
          <strong>{me.name}</strong>
          <span>On duty, {plural(me.blankets, "blanket", "blankets")}</span>
        </p>
        {!inbox.current_case && (
          <button
            type="button"
            className="button is-quiet"
            onClick={() => act(() => api.goOffDuty(token))}
          >
            End shift
          </button>
        )}
      </header>

      <Notice>{notice}</Notice>
      {error && error.status !== 401 && <Notice tone="info">No connection. Trying again…</Notice>}

      {inbox.current_case ? (
        <CurrentCase
          current={inbox.current_case}
          me={me}
          here={here}
          onMoved={movedTo}
          onArrive={(id) => act(() => api.arrive(token, id))}
          onResolve={(id, outcome, blankets, note) =>
            act(() => api.resolve(token, id, outcome, blankets, note))
          }
          onHandBack={(id, reason) => act(() => api.handBack(token, id, reason))}
        />
      ) : (
        <div className="split">
          <div className="split-side">
            <Offers
              offers={inbox.offers}
              onAccept={(id) => act(() => api.accept(token, id))}
              onDecline={(id) => act(() => api.decline(token, id))}
            />
          </div>
          <div className="split-map">
            <MapView
              label="Map of where you are and the cases on offer. Tap to correct your position."
              centre={here}
              zoom={14}
              pins={[
                ...inbox.offers.map((offer): Pin => ({
                  id: offer.case_id,
                  at: [offer.lat, offer.lon],
                  kind: "asked",
                  urgent: offer.priority_band === "URGENT",
                })),
                { id: "me", at: here, kind: "me" },
              ]}
              links={inbox.offers.map((offer): [Place, Place] => [here, [offer.lat, offer.lon]])}
              onPick={movedTo}
              recentreOn={here.join()}
            />
            <p className="hint">
              The diamond is where we think you are. Tap the map if it's wrong.
            </p>
          </div>
        </div>
      )}
    </section>
  );
}

function StartShift(props: {
  name: string;
  start: Place;
  notice: string;
  onStart: (place: Place, blankets: number) => Promise<void>;
  onSignOut: () => void;
}) {
  const [place, setPlace] = useState(props.start);
  const [blankets, setBlankets] = useState(4);
  const [starting, setStarting] = useState(false);

  async function start() {
    setStarting(true);
    await props.onStart(place, blankets);
    setStarting(false);
  }

  return (
    <div className="split">
      <div className="split-map">
        <h1>Ready, {props.name.split(" ")[0]}?</h1>
        <p>Show us where you are, so we only offer you cases you can reach.</p>
        <PlacePicker value={place} onChange={setPlace} hint="Tap the map where you are." />
      </div>
      <div className="split-side form">
        <Stepper
          label="Blankets you're carrying"
          value={blankets}
          min={0}
          max={50}
          onChange={setBlankets}
        />
        <Notice>{props.notice}</Notice>
        <div className="action-bar">
          <button
            type="button"
            className="button is-primary is-big"
            onClick={start}
            disabled={starting}
          >
            {starting ? "Starting…" : "Go on duty"}
          </button>
        </div>
        <p className="quiet">
          Keep this page open while you're on duty. Offers only appear here.{" "}
          <button type="button" className="link" onClick={props.onSignOut}>
            Not {props.name}? Sign out
          </button>
        </p>
      </div>
    </div>
  );
}
