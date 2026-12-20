# 3. Geohash cells for "who is nearby" and for merging duplicate reports

## Context

Two questions need a fast answer from DynamoDB, which has no geographic
queries: "which free volunteers are near this case?" and "is there already an
open case where this report is?"

## Decision

Index by geohash cell.

- Free volunteers are indexed by a 5-character cell (about 4 to 5 km across).
  A search queries the case's cell and its eight neighbours, then filters by
  exact distance.
- An active case owns its 7-character cell (about 150 m). Owning means a
  marker item exists for the cell, created with a must-not-exist condition.
  A report landing in an owned cell joins that case. A report within 60 m of
  a case in a neighbouring cell also joins it.

## Why

- Nine small queries instead of a scan, with no extra service to run.
- Creating the marker is atomic, so two simultaneous first reports in the
  same cell cannot both open a case.
- The geohash code is forty lines with a published test vector, and the
  Lambda package stays pure Python.

## Known limits

- **The radius must fit the cell.** A 3x3 block only guarantees to contain
  everything within one cell-width. Geohash cells get narrower away from the
  equator (about 4.0 km at Srinagar's latitude), so the widest dispatch radius
  is 4 km. A test checks this from 8° to 34° north.
- **Two first reports at the same instant on opposite sides of a cell edge**
  can open two cases a few metres apart, because each owns a different cell.
  A report arriving even slightly later merges correctly. When it does
  happen, the volunteer who arrives closes one as `DUPLICATE`.
- **Two people more than 60 m apart in the same 150 m cell** are treated as
  one case. The volunteer on scene will see both; the note field and
  `people_count` carry the detail.

## Alternatives considered

- **Amazon Location Service** for routing and travel-time ranking. A good next
  step for choosing who is truly nearest by road; not needed to decide who
  is within a few kilometres.
- **OpenSearch geo queries.** A cluster to run and pay for, for a query that
  nine key lookups answer.
