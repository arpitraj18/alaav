# What broke while building this

A running list of real defects found during the build, how each was found,
and what changed. Add to it whenever something breaks, including after
deployment.

## 1. A volunteer's own retry was told "you already have a case"

**Found by:** `test_many_volunteers_accepting_at_once_exactly_one_gets_the_case`
(real threads).

Accepting reads the case, then the volunteer. Those are two reads, not one
snapshot. A retry of the winning tap could read the case just *before* the
first tap committed (still "offered") and the volunteer just *after* (already
"busy"). It then looked like a busy volunteer trying to take a second case,
and the winner's own phone got an error.

**Fix:** a repeat is recognised from either record: the case naming this
volunteer, or the volunteer naming this case (`engine/dispatch.py`, `_accept`).

**Lesson:** two consistent reads are not a consistent pair. Only raise an
error from facts that are true on their own.

## 2. Case history came back in the wrong order

**Found by:** an API test that failed about one run in three.

History lines were keyed by timestamp in whole seconds plus a random suffix.
Opening a case and starting its first round happen in the same second, so
their order depended on the random suffix.

**Fix:** history is keyed by the case's version number, which increases with
every change (`store/keys.py`, `case_event`). Order no longer depends on the
clock at all, which also removes any effect of clock differences between
Lambda instances.

## 3. The widest search radius could miss volunteers

**Found by:** working out the cell size by hand while writing `geo.py`.

The nearby search reads a 3x3 block of geohash cells, which only guarantees
to cover one cell-width in every direction. A 5-character cell is 4.9 km tall
everywhere but only about 4.4 km wide at Patna's latitude. The first policy
had a 4.5 km round.

**Fix:** the widest round is 4 km, and a test places volunteers exactly at
the widest radius in random directions at five latitudes and checks the
search block contains them (`tests/unit/test_geo.py`).

## 4. A case with nobody close by never widened its search

**Found by:** reading the first draft of `start_round` before any test ran.

The round number only advanced when an offer was made. With nobody inside
1 km, no offer was made, so the next attempt tried 1 km again, forever.

**Fix:** a round whose circle is empty is skipped immediately. There is a
test for it (`test_an_empty_inner_circle_is_skipped`).

## 5. The simulator's volunteers answered at the wrong time

**Found by:** re-reading `sim/night.py` after the first run.

A simulated volunteer who had decided to answer in 30 seconds had that timer
removed and re-set to "now" at their next poll, so everyone answered within
one poll. The engine was fine; the simulation was kinder than intended.

**Fix:** the timer is left alone until it is due.

## 6. "Not responding" was not urgent when the weather lookup failed

**Found by:** looking at the volunteer's offer screen during a local run with
weather turned off.

Urgent needed 60 points. "Not responding" gave 50 and relied on the cold
adding the rest. With no weather reading, an unresponsive person was ranked
"high", was offered to three volunteers instead of five, and the offer showed
no urgent marking.

**Fix:** "not responding" is worth 60 on its own
(`domain/priority.py`), with a test that it is urgent when the weather is
unknown.

**Lesson:** a safety-relevant flag must not depend on an optional lookup.

## 7. Browsers could not send a report to the deployed API

**Found by:** reporting from a phone against the first AWS deployment. The
site showed "Can't reach Alaav", while the home page could still read
`/status`.

A report is a POST with a JSON body, so the browser first sends an OPTIONS
"preflight". The HTTP API's catch-all route passed that to the Lambda, whose
router had no OPTIONS route and answered 404. The CORS headers were present,
but browsers need a 2xx, so they never sent the report. GET `/status` needs no
preflight, which is why that part worked. No test caught it: the tests call the
router directly, the way API Gateway does, and no browser takes part.

**Fix:** the router is created with a CORS configuration
(`api/app.py`), which makes it answer preflights itself, and a test sends a
preflight and expects a 2xx.

**Lesson:** test the deployed API the way a browser calls it, not only the way
curl does.

## 8. The hosted site was a 404

**Found by:** opening the Amplify address after the first upload.

`tar -a -cf site.zip -C dist .` stores every path with a leading `./`, so
Amplify found no `index.html` at the top of the archive.

**Fix:** zip the named entries (`-C dist index.html assets`); `docs/deploy.md`
now says so.

## First run on AWS

`POST /sandbox/storm` against real DynamoDB in ap-south-1 (20 Dec 2026):
`passed: true` in 5.3 s. 30 simultaneous reports plus 20 retries made one
case that counted 32 reports; 40 simultaneous accepts gave one holder, 39
"already taken", 0 retries asked for, 0 unexpected errors, 0 leftover offers.

The first real case (20 Dec 2026, reported from a phone at BIT Patna, with
simulated volunteers): the stream trigger started execution
`case-a9ca97b34be2` at 15:08:34 IST and it ended `SUCCEEDED` at 15:21:49, when
the volunteer recorded the outcome. It sat unoffered until 15:17 because the
simulated volunteers had been started about 4 km away, outside the widest
round; once they were moved nearby it was offered, accepted and resolved.
That is the dispatch radius working as designed, and a reminder for demos to
start the crew where the reports will be.

## Not yet exercised

- Real DynamoDB transaction conflicts produced by many phones rather than by
  the contention test. The test ran clean (above), and in that run no caller
  was asked to retry, so the retry path has still only run against the
  in-memory stand-in.
