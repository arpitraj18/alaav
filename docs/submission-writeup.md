# Submission writeup (draft)

A starting point for the hackathon form. Rewrite it in your own words, fill in
the three blanks, and delete this line.

---

## Alaav: cold-night rescue dispatch

**The problem.** Every winter, people sleeping outdoors in north Indian cities
die of the cold. One NGO counted 474 such deaths in Delhi between 15 November
2024 and 10 January 2025. Someone who walks past a person asleep on the
pavement at 11 pm usually has nobody to tell, and a volunteer group doing
night rounds can only help the people it happens to find.

**What Alaav does.** A passer-by reports a location in about fifteen seconds,
with no account. Alaav merges duplicate reports of the same person, offers the
case to the nearest volunteers on duty in widening rounds, makes sure exactly
one of them gets it, takes the case back if that volunteer goes silent, and
shows the reporter what happened. A coordinator sees every open case and every
volunteer on one map.

**Who it is for.** A volunteer group that does night rounds and coordinates by
phone today. The model itself is proven: Delhi's shelter board and the UK's
StreetLink both run public reporting with dispatch.

**How it is built, and where AWS fits.**

- **DynamoDB** holds all state in one table. Its conditional transactions are
  what guarantee one volunteer per case and one case per spot.
- **Step Functions** runs one execution per case as a durable timer: wake the
  tick function, sleep as long as it says, repeat until the case closes.
- **Lambda** runs the HTTP API, the tick, and a stream trigger that starts
  each case's workflow.
- **API Gateway (HTTP API)** fronts the API. **Amplify Hosting** serves the site.
- **AWS SAM** and **Powertools for AWS Lambda** (both open source) define the
  infrastructure and the routing.

**How we know it works.** 128 automated tests, including real threads racing
to accept the same case. A seeded simulation of a whole night that checks the
database for consistency throughout. And a contention test anyone can run on
the live site: https://main.d38y8mzdv66n21.amplifyapp.com/#/proof. On our deployment it passed in 5.3 seconds: 30
simultaneous reports and 20 retries made one case that counted every report,
and of 40 volunteers accepting the same case at once, exactly one got it.

**What it is not yet.** It has not been used by a real volunteer group. The
timers and priority points are reasoned starting values, not field-tested.
Sign-in is a shared code. Offers are only seen while the volunteer page is
open. These are listed in the README.

**Links.** Live: https://main.d38y8mzdv66n21.amplifyapp.com (the volunteers marked "(sim)" are simulated). Code: this repository. Design decisions:
`docs/decisions/`. Bugs found while building: `docs/what-broke.md`.

**AI tools used.** Claude (Anthropic), as a coding assistant for writing and
reviewing code and documentation.
