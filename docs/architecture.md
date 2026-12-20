# Architecture

## The shape of the problem

A report comes in from the street. It has to reach one volunteer who will
actually go, and it must not be lost if that volunteer's phone dies, if five
people report the same person, or if two volunteers tap "accept" together.

That is a dispatch problem. The hard parts are all about things happening at
the same time or not happening at all:

| Situation | What must be true |
|---|---|
| The same report is sent twice (bad network) | It is recorded once |
| Several people report the same person | One case, not several |
| Two volunteers accept at the same instant | Exactly one gets the case |
| One volunteer taps accept on two cases | They get one |
| Nobody answers | The search widens; a coordinator is told |
| The volunteer who accepted goes silent | The case goes to someone else |
| A timer fires late, or twice | Nothing wrong happens |

## Components

```mermaid
flowchart LR
    R[Reporter's phone] -->|POST /reports| API
    V[Volunteer's phone] -->|inbox, accept, ping, resolve| API
    C[Coordinator's browser] -->|GET /board| API

    subgraph AWS
        API[API Gateway HTTP API] --> F1[Lambda: api]
        F1 <--> T[(DynamoDB table)]
        T -- change stream: new case --> F3[Lambda: stream]
        F3 -- start execution, named after the case --> SF[Step Functions: case workflow]
        SF -- every wake-up --> F2[Lambda: tick]
        F2 <--> T
    end

    F1 -. feels-like temperature .-> W[Open-Meteo]
```

- **DynamoDB** holds everything in one table. Its conditional transactions are
  what make the guarantees above hold. See [data-model.md](data-model.md).
- **Lambda: api** serves every HTTP route. It checks input and sessions and
  calls the engine.
- **Step Functions** runs one small workflow per case: call the tick function,
  sleep for as long as it says, repeat until the case is closed. It is a
  timer that survives restarts, and its execution history shows what happened
  to a case and when.
- **Lambda: tick** looks at one case and does whatever is due.
- **Lambda: stream** starts the workflow when a new case appears in the table.

## The life of a case

```mermaid
stateDiagram-v2
    [*] --> OPEN: first report
    OPEN --> OFFERED: volunteers in range
    OFFERED --> ASSIGNED: one volunteer accepts
    OFFERED --> OPEN: round timed out, or everyone declined
    ASSIGNED --> ON_SCENE: volunteer arrives
    ASSIGNED --> OPEN: volunteer silent, or hands back
    ON_SCENE --> OPEN: volunteer hands back
    ASSIGNED --> RESOLVED: volunteer closes
    ON_SCENE --> RESOLVED: volunteer closes
    OPEN --> EXPIRED: too old
    OFFERED --> EXPIRED: too old
    OPEN --> CANCELLED: coordinator
    OFFERED --> CANCELLED: coordinator
    ASSIGNED --> CANCELLED: coordinator
    ON_SCENE --> CANCELLED: coordinator
    RESOLVED --> [*]
    EXPIRED --> [*]
    CANCELLED --> [*]
```

Offer rounds widen: 1 km and 3 volunteers, then 2.5 km and 4, then 4 km and 6
(see `domain/policy.py`). An urgent case is offered to two more people per
round. A round whose circle is empty is skipped.

## How the guarantees are kept

**One rule for every change.** Read the current state, check the rule, change
a copy, and write it back *only if the stored version is still the one that
was read*. If the write is refused, read again and decide again. This is
`engine/locking.py`, and every function in `engine/` follows it.

**One transaction per change.** Accepting a case writes the case, the
volunteer, the history line, and removes every other volunteer's invitation,
as a single DynamoDB transaction. There is no moment at which the case has a
volunteer but the volunteer does not have the case.

**Timers are only reminders.** The workflow wakes the tick function; the tick
function reads the table and acts on what it finds. A tick that is late,
duplicated, or overtaken by a volunteer's tap finds nothing to do. The
decision is always made from stored state, never from the fact that a timer
fired.

**Claiming by creating.** "At most one active case per map cell" is enforced
by creating a marker item with a must-not-exist condition. "This report was
already handled" works the same way with the report's key.

## Code layout

```
backend/src/alaav/
  domain/     plain data and pure rules: models, geohash, priority, policy
  store/      DynamoDB: keys, items, conditional writes
  engine/     intake, dispatch, fieldwork, closing, reconcile (the tick), views
  api/        routes, request checks, session tokens
  handlers/   the three Lambda entry points
  sandbox/    the on-demand contention test
backend/sim/        a seeded simulated night, and the invariant checker
backend/devserver/  the same API on your laptop, with in-memory stand-ins for AWS
backend/tests/
frontend/src/       the site: report, track, volunteer, coordinator board, proof
scripts/            simulated volunteers that drive the public API
infra/              SAM template and the workflow definition
```

Dependencies point one way: `api` and `handlers` use `engine`; `engine` uses
`store` and `domain`; `domain` uses nothing. The engine takes its clock,
table and weather source as arguments (`engine/services.py`), which is why
the tests can run a whole night in seconds with a fake clock.

## How it is tested

| Layer | What runs | Where |
|---|---|---|
| Pure rules | geohash, priority, tokens, input checks | `tests/unit` |
| Engine | every transition, against an in-memory DynamoDB | `tests/engine` |
| Concurrency | real threads racing on the same case | `tests/engine/test_concurrency.py` |
| HTTP | API Gateway events in, responses out | `tests/api` |
| Whole night | seeded simulation with invariant checks throughout | `tests/simulation`, `python -m sim` |
| Real DynamoDB | the same races, on the deployed table | `POST /sandbox/storm` |

The in-memory DynamoDB does not reproduce real transaction conflicts, so the
last row matters: it is the only one that exercises true concurrent writes.
