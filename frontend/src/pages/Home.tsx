import { useEffect, useState } from "react";
import { api } from "../api";
import { Rail, Screen, type RailStep } from "../components/parts";
import { plural, span } from "../lib/format";
import { usePolling } from "../lib/hooks";
import type { PublicStatus } from "../types";

const STATUS_MS = 30_000;

export function Home() {
  const { data: status } = usePolling(() => api.status(), STATUS_MS);

  return (
    <Screen wide>
      <section className="hero">
        <div className="hero-words">
          <h1 className="home-name" lang="hi">
            अलाव
          </h1>
          <p className="home-question" lang="hi">
            ठंड में कोई बाहर सो रहा है?
          </p>
          <p className="home-pitch">
            Someone sleeping out in the cold? Tell us where. A volunteer nearby will go, and you can
            see what happened.
          </p>
          <div className="hero-actions">
            <a className="button is-primary is-big" href="#/report">
              Report someone in the cold
            </a>
            <a className="button is-big" href="#/volunteer">
              I'm a volunteer
            </a>
          </div>
          {status && <Tonight status={status} />}
        </div>
        <Example />
      </section>

      <section className="band">
        <h2>After you report</h2>
        <ol className="steps">
          <li>
            <strong>We ask the nearest volunteers.</strong>
            The closest few on duty see it on their phones. If nobody answers in a minute, we look
            further out.
          </li>
          <li>
            <strong>One of them goes.</strong>
            The first to accept gets it. Everyone else is told it's taken, so two people never make
            the same trip.
          </li>
          <li>
            <strong>If they can't make it, we ask again.</strong>A volunteer whose phone goes quiet
            doesn't leave anyone waiting. The case goes to someone else.
          </li>
          <li>
            <strong>You see what happened.</strong>
            Your link shows when help arrived and how it ended. You never need an account.
          </li>
        </ol>
      </section>

      <section className="band">
        <h2>Where do you come in?</h2>
        <div className="doors">
          <a className="door" href="#/report">
            <h3>You saw someone</h3>
            <p>Mark the place on a map and send. It takes about fifteen seconds.</p>
            <span>Report someone in the cold</span>
          </a>
          <a className="door" href="#/volunteer">
            <h3>You go out at night</h3>
            <p>Go on duty and cases near you come to your phone. Take the ones you can reach.</p>
            <span>Join tonight's volunteers</span>
          </a>
          <a className="door" href="#/board">
            <h3>You run the group</h3>
            <p>Every open case and every volunteer on one map, with how the night is going.</p>
            <span>Open the coordinator board</span>
          </a>
        </div>
      </section>

      <section className="band band-pair">
        <div>
          <h2>What we keep, and what we don't</h2>
          <ul className="plain-list">
            <li>No account, name or phone number to report.</li>
            <li>No photos. A place and a landmark are enough.</li>
            <li>Only volunteers and coordinators see where someone is.</li>
            <li>Reports are deleted after 45 days.</li>
          </ul>
        </div>
        <div>
          <h2>Does it hold up?</h2>
          <p>
            A system like this breaks when two things happen at the same instant: two volunteers
            accept one case, or five people report the same person. There is a button that makes
            exactly that happen, on the live database, and shows you the result.
          </p>
          <a className="button" href="#/proof">
            Try to break it
          </a>
        </div>
      </section>

      <p className="home-meaning">
        <span lang="hi">अलाव</span> (alaav) is the roadside fire people gather around on winter
        nights.
      </p>
    </Screen>
  );
}

/** One honest line about right now, from live counts. */
function Tonight({ status }: { status: PublicStatus }) {
  if (status.volunteers_on_duty === 0) {
    return (
      <p className="tonight is-empty">
        No volunteers are on duty right now. A report waits for the next one who comes on. In an
        emergency, call 112.
      </p>
    );
  }
  const reached = status.reached_last_24_hours;
  return (
    <p className="tonight">
      {plural(status.volunteers_on_duty, "volunteer is", "volunteers are")} on duty right now.
      {reached > 0 && ` ${plural(reached, "person", "people")} reached in the last 24 hours.`}
      {status.typical_wait_seconds !== null &&
        ` A volunteer usually accepts within ${span(status.typical_wait_seconds)}.`}
    </p>
  );
}

const EXAMPLE_STAGE_MS = 2800;

const EXAMPLE: { headline: string; steps: RailStep[] }[] = [
  {
    headline: "Looking for a volunteer nearby.",
    steps: [
      { title: "Report received", state: "done", cold: true },
      { title: "Finding a volunteer", state: "now", cold: true },
      { title: "Volunteer arrives", state: "later" },
      { title: "What happened", state: "later" },
    ],
  },
  {
    headline: "Meera is on the way.",
    steps: [
      { title: "Report received", state: "done", cold: true },
      { title: "Meera is on the way", detail: "About 700 m away.", state: "now" },
      { title: "Volunteer arrives", state: "later" },
      { title: "What happened", state: "later" },
    ],
  },
  {
    headline: "Meera is with them now.",
    steps: [
      { title: "Report received", state: "done", cold: true },
      { title: "A volunteer accepted", state: "done" },
      { title: "Meera is with them", state: "now" },
      { title: "What happened", state: "later" },
    ],
  },
  {
    headline: "They were given a blanket.",
    steps: [
      { title: "Report received", state: "done", cold: true },
      { title: "A volunteer accepted", state: "done" },
      { title: "A volunteer got there", state: "done" },
      { title: "They were given a blanket.", state: "done" },
    ],
  },
];

/**
 * A made-up report playing through its four stages, to show what the reporter's
 * page looks like. It is labelled as an example because it is one.
 */
function Example() {
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [stage, setStage] = useState(still ? EXAMPLE.length - 1 : 0);

  useEffect(() => {
    if (still) return;
    const timer = setInterval(
      () => setStage((current) => (current + 1) % EXAMPLE.length),
      EXAMPLE_STAGE_MS,
    );
    return () => clearInterval(timer);
  }, [still]);

  const { headline, steps } = EXAMPLE[stage];
  return (
    <figure className={stage === 0 ? "example is-cold" : "example"}>
      <figcaption>What you see after you report. This one is an example.</figcaption>
      <p className="example-headline">{headline}</p>
      <Rail steps={steps} />
    </figure>
  );
}
