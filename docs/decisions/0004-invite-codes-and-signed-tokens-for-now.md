# 4. Invite codes and signed session tokens, for now

## Context

Volunteers see where vulnerable people are. That must not be open to the
public. At the same time a volunteer group has to be able to onboard someone
at 10 pm on a cold night in under a minute.

## Decision

- A volunteer joins by entering a group join code. A coordinator signs in
  with a separate code.
- The server answers with a session token: a small payload (who, role,
  expiry) signed with HMAC-SHA256 using a secret only the server has
  (`api/sessions.py`). Tokens last 16 hours.
- Reporting and following your own report need no account.

## Why

- Joining takes a name and a code. No email, no password reset flow.
- It is about seventy lines, fully tested, with no moving parts to
  misconfigure during a short build.

## What this does not give us, and what a real deployment needs

- **No individual revocation.** Removing one volunteer means changing the
  join code (stops new joins) and the session secret (signs everyone out).
- **Shared codes leak.** Anyone who learns the join code can join.
- **Secrets are Lambda environment variables.** They are marked `NoEcho` in
  the template, but anyone with console access to the function can read them.

For real use: Amazon Cognito user pools with phone-number sign-in, an HTTP API
JWT authorizer in front of the volunteer and coordinator routes, coordinator
approval of new volunteers, and the secret moved to AWS Secrets Manager. The
routes and the engine would not change; only `_signed_in` in `api/app.py`.
