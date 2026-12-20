# Data model

One DynamoDB table. Every item has a partition key `pk` and a sort key `sk`.
Key formats are built in one place: `backend/src/alaav/store/keys.py`.

## Items

| What | pk | sk | Notes |
|---|---|---|---|
| Case | `CASE#<case_id>` | `META` | The case itself. Carries `version`. |
| Case history | `CASE#<case_id>` | `EVENT#<version>#<random>` | One per change, ordered by case version. |
| Cell marker | `CELL#<realm>#<geohash7>` | `ACTIVE` | Exists while the cell has an active case. |
| Report receipt | `REPORT#<realm>#<client_key>` | `META` | Proof a report was handled; makes retries harmless. |
| Tracking pointer | `TRACK#<token>` | `META` | Maps a reporter's link to a case. |
| Volunteer | `VOL#<volunteer_id>` | `META` | Carries `version`. |
| Offer | `VOL#<volunteer_id>` | `OFFER#<case_id>` | A volunteer's inbox is one query. |
| Weather cache | `WEATHER#<geohash4>` | `CURRENT` | Feels-like temperature, kept 15 minutes. |

`realm` is `live` for real data. The contention test uses a throwaway realm
(`sandbox-…`) so its volunteers and cases can never mix with real ones.

## Indexes

| Index | Partition key | Sort key | Holds | Used for |
|---|---|---|---|---|
| `gsi1` | `AVAIL#<realm>#<geohash5>` | `VOL#<id>` | Volunteers who are free and have a position | "Who is near this case?" |
| `gsi2` | `STATUS#<realm>#<status>` | `<opened_at>#<case_id>` | Cases | Board; finding waiting cases |
| `gsi2` | `DUTY#<realm>` | `VOL#<id>` | Volunteers on duty | Board |

Index attributes are written only when an item should be found. A volunteer
who becomes busy loses `gsi1pk` in the same write, and so leaves the index.

Indexes lag the table slightly. Where that matters (choosing who to offer a
case to), ids come from the index and the items are re-read from the table.

## Access patterns

| Need | How |
|---|---|
| Load a case or volunteer | Get by key |
| Has this report been handled? | Get `REPORT#…` |
| Is there an open case here? | Batch-get 9 cell markers (the cell and its neighbours) |
| Free volunteers near a point | Query `gsi1` for 9 cells, then batch-get to confirm |
| A volunteer's inbox | Query `VOL#<id>` with `sk` beginning `OFFER#` |
| A case's history | Query `CASE#<id>` with `sk` beginning `EVENT#` |
| Cases in a status | Query `gsi2` |
| A reporter following a case | Get `TRACK#<token>`, then the case |

The app never scans the table. `Table.scan` exists for tests and audits.

## Why geohash cells

A geohash names a rectangle; a longer geohash is a smaller rectangle.

- **7 characters (about 150 m)** for cases. One active case per cell is how
  duplicate reports are merged without a search.
- **5 characters (about 4.9 km north-south, 4.0 to 4.8 km east-west across
  India)** for volunteers. Looking in a cell and its eight neighbours finds
  everyone within one cell-width, so the widest dispatch radius is kept at
  4 km. `tests/unit/test_geo.py` checks this for latitudes from Kanyakumari to
  Srinagar.

## Clean-up

Closed cases, their history, receipts and tracking pointers carry a `ttl`
45 days out and are removed by DynamoDB. TTL removal can lag by days, which
is fine for clean-up. It is never used for timing; the workflow does that.
