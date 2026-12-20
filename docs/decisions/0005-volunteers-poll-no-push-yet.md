# 5. Volunteers' phones poll; there is no push yet

## Context

A volunteer has to find out about an offer within seconds, and the system has
to know an assigned volunteer is still there.

## Decision

The volunteer app polls `GET /me/inbox` every few seconds while it is open,
and sends its position every 30 to 60 seconds. The position update doubles as
a heartbeat.

## Why

- It works in any mobile browser with no install, no notification permission
  and no push service to set up.
- The inbox is a single-partition query; polling it is cheap.

## Consequences, stated plainly

- **Offers are only seen while the app is open.** A volunteer on duty has to
  keep the page in front of them, as they would a walkie-talkie.
- **A phone in a pocket stops pinging.** Browsers pause pages in the
  background. For that reason an assigned volunteer is given 10 minutes of
  silence before the case is taken back, and a case is never taken from a
  volunteer who has marked themselves on scene. The app should hold a screen
  wake lock while a volunteer is travelling.
- A demo can set a short silence limit (`SilenceLimitSeconds`) to show the
  re-dispatch quickly. That is a demo setting, not a recommendation.

## Next step

Web Push for offers, or an SMS through Amazon SNS. SMS to Indian numbers
requires sender registration, which is why it is not in this build.
