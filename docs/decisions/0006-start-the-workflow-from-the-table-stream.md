# 6. Start the workflow from the table's stream, not from the request

## Context

Creating a case involves two systems: DynamoDB (save the case) and Step
Functions (start its workflow). They cannot be changed in one transaction.
If the request saved the case and then crashed before starting the workflow,
the case would sit there with nothing watching it.

## Decision

The request only writes to DynamoDB. The table's change stream delivers each
new case to a small Lambda (`handlers/stream.py`) that starts the workflow.
The execution is named after the case id.

This is the transactional outbox pattern, with the table's own stream as the
outbox.

## Why

- If the case is saved, the stream will deliver it. If the stream Lambda
  fails, the record is delivered again.
- Naming the execution after the case makes starting it safe to repeat: Step
  Functions refuses a second execution with the same name.

## Also

The report request additionally runs one tick itself, so the first offer goes
out in the same request instead of a second later. That is an optimisation,
not the guarantee. If it fails, the request still succeeds and the workflow
picks the case up.

The stream filter only passes inserts of cases in the `live` realm, so the
contention test's sandbox cases never start workflows.
