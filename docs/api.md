# API

Base URL: the `ApiUrl` output of the deployed stack. All bodies are JSON.

Errors look like `{"error": "<code>", "message": "<text for a person>"}`.

| HTTP | `error` | Meaning |
|---|---|---|
| 400 | `invalid_input` | Something in the request is wrong; the message says what |
| 401 | `not_signed_in` | Missing, bad or expired session, or a wrong code |
| 403 | `wrong_role` | Signed in, but not allowed here |
| 404 | `not_found` | No such case, volunteer or tracking link |
| 409 | `already_taken`, `volunteer_busy`, `not_allowed` | The request makes sense but the state has moved on |
| 429 | `slow_down` | The contention test ran a moment ago |
| 503 | `too_busy` | Lost the write race repeatedly; nothing changed, retry |

Volunteer and coordinator routes need `Authorization: Bearer <token>`.

## Public

### `POST /reports`

```json
{
  "client_key": "b1f6c3e2-0d1a-4c57-9a55-1f0e3a6d2c11",
  "lat": 25.6102, "lon": 85.1415,
  "people_count": 1,
  "unresponsive": false, "child": false, "elderly": true,
  "note": "near the tea stall, under the flyover"
}
```

`client_key` is made up by the reporter's device, once per report. Sending the
same report again with the same key is safe. Only `client_key`, `lat` and
`lon` are required.

Returns `201`:

```json
{ "tracking_token": "k3J…", "merged": false }
```

`merged` is true when the report joined a case someone else had already opened.

### `GET /track/<tracking_token>`

What the reporter may see. No coordinates, no surnames.

```json
{
  "status": "ASSIGNED", "outcome": null, "report_count": 2,
  "opened_at": 1766000000, "assigned_at": 1766000042,
  "arrived_at": null, "closed_at": null,
  "volunteer": { "first_name": "Asha", "distance_m": 700 }
}
```

### `GET /status`

Counts anyone may see, so a reporter knows whether someone is out tonight.
Nothing that locates a person or names a volunteer.

```json
{
  "volunteers_on_duty": 4, "waiting": 1,
  "reached_last_24_hours": 7, "typical_wait_seconds": 45
}
```

### `POST /sandbox/storm`

Runs the contention test against the live table, in an isolated realm, and
returns the audit. At most once every 20 seconds.

### `GET /health`

`{"ok": true}`

## Volunteers

| Route | Body | Does |
|---|---|---|
| `POST /volunteers/join` | `{"name", "join_code"}` | Creates a volunteer; returns `{"volunteer_id", "token"}` |
| `POST /me/duty` | `{"on": true, "lat", "lon", "blankets"}` or `{"on": false}` | Go on or off duty |
| `PUT /me/location` | `{"lat", "lon"}` | Position update; also the heartbeat. Send every 30 to 60 s |
| `GET /me/inbox` | | `{"me", "current_case", "offers"}`. Poll every few seconds |
| `POST /cases/<id>/accept` | | Take an offered case |
| `POST /cases/<id>/decline` | | Say no; you are not asked again for this case |
| `POST /cases/<id>/arrive` | | Mark yourself on scene |
| `POST /cases/<id>/resolve` | `{"outcome", "blankets_given", "note"}` | Close the case |
| `POST /cases/<id>/hand-back` | `{"reason"}` | You cannot continue; the case is re-offered |

`outcome` is one of `BLANKET_GIVEN`, `MOVED_TO_SHELTER`, `DECLINED_HELP`,
`NOT_FOUND`, `DUPLICATE`, `MEDICAL_HANDOVER`.

Every volunteer action returns the volunteer's fresh inbox, so the app can
redraw from the response.

## Coordinators

| Route | Body | Does |
|---|---|---|
| `POST /coordinator/login` | `{"code"}` | Returns `{"token"}` |
| `GET /board` | | Active cases, volunteers on duty, last 24 hours' results |
| `GET /cases/<id>` | | One case with its full history |
| `POST /cases/<id>/cancel` | `{"reason"}` | Close a case in any state |

## Times

All times are whole seconds since the Unix epoch (UTC). Format them in the client.
