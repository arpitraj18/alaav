# Alaav

**Cold-night rescue dispatch.** You are walking home at 11 pm, it is 6 °C, and
someone is asleep on the pavement without a blanket. Alaav lets you report it
in a few seconds, gets that report to one nearby volunteer who will actually
go, and tells you when help arrived.

*Alaav* (अलाव) is the roadside fire people gather around on winter nights.

Built for Winter Hacks (Bharat Builds Tour, WeMakeDevs and AWS Builder Center), December 2026.

| | |
|---|---|
| Live demo | [main.d38y8mzdv66n21.amplifyapp.com](https://main.d38y8mzdv66n21.amplifyapp.com) (volunteers named "(sim)" are simulated) |
| Demo video | _add the link_ |
| Status | Deployed on AWS (ap-south-1) and run end to end from a phone. Not yet used in the field. |

![The home page on a laptop](docs/screenshots/home.png)

| Reporting, on a laptop | A volunteer's offer, on a phone | The reporter's link, on a phone |
|---|---|---|
| ![Report form with the map beside the questions](docs/screenshots/report.png) | ![An offer on a volunteer's phone](docs/screenshots/volunteer-offer.png) | ![The reporter sees a volunteer on the way](docs/screenshots/reporter-tracking.png) |

![Coordinator board](docs/screenshots/coordinator-board.png)

Screenshots are from a local run. Volunteers whose names end in "(sim)" are
driven by `scripts/demo_crew.py`. Every screen works on a phone, a tablet and
a laptop; [decision 8](docs/decisions/0008-what-the-site-borrows-and-how-it-adapts.md)
says how, and what the design borrows from StreetLink and Be My Eyes.

## Why

Every winter, people sleeping outdoors in north Indian cities die of the cold.
One NGO's count for Delhi alone was
[474 deaths between 15 November 2024 and 10 January 2025](https://idronline.org/wp-content/uploads/2025/01/Delhi-Winter-Homeless-Deaths-Annexure-A.pdf).

Reporting and dispatch is a proven model. Delhi's shelter board runs
[night rescue teams dispatched from a control room](https://www.newsdrum.in/national/as-mercury-dips-delhi-govt-rolls-out-winter-action-plan-to-shelter-homeless-10754978),
and the UK's StreetLink has received
[more than half a million alerts](https://www.timeout.com/uk/news/seen-someone-sleeping-rough-in-cold-weather-tell-streetlink-120722)
from the public. Alaav is that dispatch desk for a volunteer group that does
not have one.

## What it does

1. **Report.** Location, how many people, three optional flags (unresponsive,
   child, elderly) and a short note. No account.
2. **Merge.** Five people reporting the same person produce one case. A later
   report that says more ("he is not responding") raises the priority.
3. **Offer.** The case goes to the few nearest volunteers on duty. If nobody
   accepts within a minute, the search widens: 1 km, then 2.5 km, then 4 km.
4. **Assign.** The first volunteer to accept gets the case. Everyone else's
   offer disappears. Two volunteers can never both get it.
5. **Watch.** If the assigned volunteer goes silent, the case is taken back
   and offered again. If nobody can be reached, a coordinator is alerted.
6. **Close the loop.** The volunteer records what happened. The reporter's
   link shows it.

## Where AWS fits

| Service | What it does here |
|---|---|
| **DynamoDB** | The single source of truth. Conditional transactions are what guarantee "exactly one volunteer per case". Its change stream starts each case's workflow. |
| **Step Functions** | One execution per case: wake the tick function, sleep, repeat. A timer that survives restarts, and a readable history of each case. |
| **Lambda** | Three functions: the HTTP API, the tick, and the stream trigger. |
| **API Gateway (HTTP API)** | Public endpoint, CORS and throttling. |
| **Amplify Hosting** | Serves the built site over HTTPS. |
| **AWS SAM** (open source) | All infrastructure in one template: `infra/template.yaml`. |
| **Powertools for AWS Lambda** (open source) | Routing and structured logs. |

[docs/architecture.md](docs/architecture.md) has the diagrams.

## What is guaranteed, and how it is checked

| Guarantee | How it is kept | Checked by |
|---|---|---|
| A report sent twice is recorded once | The report's key is created with a must-not-exist condition | `test_one_report_retried_many_times_at_once_is_counted_once` |
| Simultaneous reports of one spot open one case | The map cell is claimed with a must-not-exist condition | `test_many_people_reporting_one_spot_at_once_open_one_case` |
| Exactly one volunteer gets a case | Case and volunteer are written in one transaction, each only if unchanged since read | `test_many_volunteers_accepting_at_once_exactly_one_gets_the_case` |
| A volunteer holds at most one case | Same transaction | `test_one_volunteer_accepting_two_cases_at_once_gets_one` |
| A late or repeated timer does no harm | Timers only trigger a fresh look at stored state | `test_a_repeated_tick_does_nothing_new`, `test_accept_racing_with_the_round_timer` |
| A silent volunteer does not strand a case | The tick compares the last ping with a limit | `test_a_silent_volunteer_loses_the_case_and_it_goes_to_someone_else` |
| A reporter never sees a location | The tracking view is built without one | `test_a_reporter_can_follow_progress_without_seeing_where_anyone_is` |

## Try to break it

`POST /sandbox/storm` runs a contention test against the deployed table, in
an isolated sandbox: 30 people report one spot at the same instant, one
report is retried 20 times at once, and 40 volunteers accept the same case at
once. It then reads the table back and reports what it found.

Result on our deployment (ap-south-1, 20 December 2026, real DynamoDB):

```
passed: true, 5.3 s
reports: 30 sent at once + 20 retries of one report
         -> 1 case created, 32 of 32 reports counted, 0 asked to retry
accepts: 40 volunteers offered the case, 40 accepted at once
         -> 1 accepted, 39 told it was already taken,
            1 volunteer holding the case, 0 leftover offers, 0 unexpected errors
```

Anyone can run it again from the live site's "Try to break it" page.

## A simulated night

`python -m sim` plays out a night with a seeded random generator: volunteers
who answer slowly, ignore offers, decline, or vanish after accepting;
duplicate reports; timers that fire late or twice. After every two simulated
minutes the whole table is checked against the invariants in
`backend/sim/invariants.py`.

```
SIMULATION (seeded, in-memory). These are not field results.
  seed 7, 120 simulated minutes, 10 volunteers, 40 sightings
  reports sent                 76
  merged into an open case     36
  cases opened                 40
  resolved                     40
  still open when the run ends 0
  volunteers dropped (silent)  5
  report to first assignment   median 31 s, p90 251 s
  assigned in round            {1: 13, 2: 15, 3: 6, 4: 2, 5: 2, 6: 1, 9: 1}
  report to resolved           median 760 s
  invariant checks             61 run, 0 violations
```

These numbers describe the simulator's assumptions (travel speed, how often
volunteers ignore their phones), not the real world. The line that carries
over is the last one.

The same night with half the volunteers (`--seed 21 --volunteers 5`) goes
much worse, as it should: median 502 s to first assignment, 6 of 38 cases
still open at the end, and still 0 violations. Too few volunteers makes the
service slow. It must never make the data wrong.

## Run it yourself

No AWS account is needed for any of this.

**The whole app, on your laptop.** Three terminals:

```bash
# 1. The backend: real engine and API, in-memory stand-ins for DynamoDB and Step Functions
pip install -r backend/requirements-dev.txt
cd backend && PYTHONPATH=src:. python -m devserver --fast

# 2. The site, at http://localhost:5173
cd frontend && npm install && npm run dev

# 3. Five simulated volunteers; one goes silent after accepting
python scripts/demo_crew.py --api http://localhost:8787 --join-code warm-hands --vanish-one
```

On Windows PowerShell, the first one is
`cd backend; $env:PYTHONPATH="src;."; python -m devserver --fast`.

Then open `http://localhost:5173/#/board` (code `night-desk-42`) in one window
and `http://localhost:5173/#/report` in another, and send a report.

**The checks.**

```bash
python -m pytest                    # 128 tests, about a minute and a half
ruff check backend scripts && mypy  # lint and type-check
cd backend && PYTHONPATH=src:. python -m sim --seed 3   # a simulated night
cd frontend && npm run build        # type-check and build the site
```

To deploy to your own AWS account: [docs/deploy.md](docs/deploy.md).
To film it: [docs/demo-script.md](docs/demo-script.md).

## Repository map

```
backend/src/alaav/
  domain/      plain data and pure rules (models, geohash, priority, policy)
  store/       DynamoDB access (keys, items, conditional writes)
  engine/      the rules that change state (intake, dispatch, fieldwork, closing, reconcile)
  api/         HTTP routes, input checks, session tokens
  handlers/    Lambda entry points
  sandbox/     the contention test
backend/sim/        simulated night and invariant checker
backend/devserver/  the API on your laptop, no AWS
backend/tests/      unit, engine, concurrency, API, simulation
frontend/src/
  pages/       Home, Report, Track, Volunteer, Board, Proof
  components/  the map, and small shared parts
  lib/         words, formatting, hooks, session
  styles/      one stylesheet, with the design reasoning at the top
scripts/       simulated volunteers that drive the public API
infra/         SAM template, workflow definition
docs/          architecture, data model, API, deploy guide, demo script, decisions, what broke
```

Good places to start reading:

- `engine/locking.py`: the one pattern every state change follows. Short.
- `engine/dispatch.py`: offering and accepting.
- `engine/reconcile.py`: what happens each time a case's workflow wakes up.
- `domain/policy.py`: every number that shapes dispatch, with the reasoning.
- `frontend/src/lib/words.ts`: every status and outcome, named once for the whole site.

## Design decisions

Each has a short record of what was chosen, why, and what was given up.

1. [One workflow per case; all decisions in the tick](docs/decisions/0001-one-workflow-per-case-all-decisions-in-the-tick.md)
2. [Optimistic locking, one transaction per change](docs/decisions/0002-optimistic-locking-one-transaction-per-change.md)
3. [Geohash cells for "nearby" and for merging](docs/decisions/0003-geohash-cells-for-nearby-and-for-merging.md)
4. [Invite codes and signed tokens, for now](docs/decisions/0004-invite-codes-and-signed-tokens-for-now.md)
5. [Volunteers poll; no push yet](docs/decisions/0005-volunteers-poll-no-push-yet.md)
6. [Start the workflow from the table stream](docs/decisions/0006-start-the-workflow-from-the-table-stream.md)
7. [What each person can see](docs/decisions/0007-what-each-person-can-see.md)
8. [What the site borrows, and how it adapts to screens](docs/decisions/0008-what-the-site-borrows-and-how-it-adapts.md)

[docs/what-broke.md](docs/what-broke.md) lists the real bugs found while building, and how.

## Limits

- **No field use yet.** Timers, radii and priority points are reasoned
  starting values (`domain/policy.py`, `domain/priority.py`). They need tuning
  with a real volunteer group.
- **Not an emergency service.** For someone unresponsive, call 112 first.
- **Offers are seen only while the volunteer app is open.** There is no push
  notification yet.
- **Sign-in is a shared code.** Fine for one trusted group; a wider rollout
  needs real accounts ([decision 4](docs/decisions/0004-invite-codes-and-signed-tokens-for-now.md)).
- **Two first reports at the same instant across a map-cell edge** can open
  two cases a few metres apart ([decision 3](docs/decisions/0003-geohash-cells-for-nearby-and-for-merging.md)).
- **The site has no automated tests.** It is type-checked, and every screen
  was walked through in a real browser against the local backend.
- **Tested on AWS with simulated volunteers, not real ones.** One case went
  end to end on the deployment: reported from a phone, its Step Functions
  execution started by the stream trigger, offered, accepted, resolved, and the
  execution ended `SUCCEEDED`. The volunteers were `scripts/demo_crew.py`.

## Credits

- Weather data by [Open-Meteo](https://open-meteo.com/), licensed CC BY 4.0, used under its free non-commercial terms.
- AI assistance: the code was written with Claude (Anthropic) as a coding
  assistant, as the hackathon rules allow.
- Maps © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, drawn with Leaflet.
- Typefaces: Yatra One and Mukta, both under the SIL Open Font License.
- Open-source libraries: Powertools for AWS Lambda, boto3, React, Leaflet, Vite; for testing, moto, pytest, ruff, mypy, cfn-lint.

## Licence

MIT. See [LICENSE](LICENSE).
