# 1. One workflow per case; all decisions in the tick function

## Context

A case needs things to happen later: end an offer round after a minute, notice
a volunteer who has gone silent, give up when the night is over. Something has
to wake up at the right moments, and it must keep working across Lambda
restarts and deployments.

## Decision

Each case gets one Step Functions execution. It does only this:

    call tick(case_id)  ->  {done, wait_seconds}
    if done: stop
    sleep wait_seconds, then repeat

Every rule lives in `engine/reconcile.py`. A tick reads the case from the
table and does whatever is due *given what it finds*. Nothing is remembered
between ticks.

## Why

- A tick that arrives late, twice, or after a volunteer has already acted
  finds nothing to do. Timers cannot cause a wrong action, only a redundant
  look.
- All dispatch logic is ordinary Python that runs under a fake clock. The
  workflow definition is fifteen lines with nothing to get wrong.
- The execution history in the Step Functions console is a readable record of
  one case.

## Alternatives considered

- **DynamoDB TTL as a timer.** Rejected: AWS documents that expired items are
  deleted "within a few days", so it cannot time a 60-second round.
- **EventBridge Scheduler, one schedule per deadline.** Workable, and what we
  would use for far-future timers. It needs a schedule created and cleaned up
  per deadline, and gives no single view of a case's life.
- **Encoding the rounds as workflow states.** The diagram looks better, but the
  rules would be split between JSON and Python and could not be unit-tested.
- **SQS delay queues.** Delay is capped at 15 minutes and there is no
  per-case view.

## Consequences

- A case that waits a long time ticks many times. The tick backs off (30 s up
  to 120 s) and cases expire after 12 hours, which keeps an execution far
  below the 25,000-event history limit.
- Reaction to a timer can be a second or so late. Actions taken by people
  (accept, decline, resolve) are applied immediately by the API and never wait
  for a tick.
