# 2. Optimistic locking, and one transaction per change

## Context

Two volunteers can accept the same case in the same millisecond. A volunteer's
accept can race the timer that ends the round. Whatever happens, a case must
end up with at most one volunteer, and a volunteer with at most one case.

## Decision

Cases and volunteers carry a `version` number. Every change:

1. reads the current item(s),
2. checks the rule against them,
3. writes the new item(s) in one DynamoDB transaction, each with the
   condition "the stored version is still the one I read".

If the condition fails, the code starts again from step 1 with fresh data
(`engine/locking.py`). The second volunteer to accept re-reads, sees the case
is assigned, and is told so.

Changes that touch two things (accepting touches the case and the volunteer)
put both writes, the history line and the removal of other offers into the
same transaction.

## Why

- No locks are held, so nothing can be left locked by a crashed Lambda.
- The rule is checked in plain Python against plain objects, which keeps it
  readable, and DynamoDB only has to answer "has this changed?".
- It is one pattern used everywhere. Reading one engine function teaches all
  of them.

## Alternatives considered

- **Lock items** (write a lock, do the work, delete the lock). Needs lock
  expiry and clean-up, and a crash between steps leaves a mess.
- **A FIFO queue per case** to serialise changes. Correct, but every tap would
  become asynchronous: the volunteer could not be told "you got it" in the
  response.
- **Fine-grained update expressions** instead of replacing the whole item.
  Fewer conflicts, but the rules would live inside expression strings.

## Consequences

- Under heavy contention on one item, losers retry. Retries are bounded
  (10 attempts with a short random wait); after that the caller gets
  `too_busy` and nothing has changed.
- Counting duplicate reports is done with an atomic add that skips the
  version check, because counting gives the same result in any order. It
  still bumps the version so that anyone holding an older copy re-reads.
- Real DynamoDB can also refuse a transaction because another transaction is
  touching the same item at that moment. That is treated the same as a failed
  condition: read again, decide again (`store/table.py`).
