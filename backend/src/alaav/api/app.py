"""The HTTP API. docs/api.md lists every route with an example.

Three audiences:

    public        anyone can report, and follow their own report by its link
    volunteer     needs a session from /volunteers/join
    coordinator   needs a session from /coordinator/login

Routes stay thin: check the session, check the input, call the engine,
shape the answer. Rules live in the engine.
"""

from __future__ import annotations

import json
from typing import Any

from aws_lambda_powertools import Logger
from aws_lambda_powertools.event_handler import (
    APIGatewayHttpResolver,
    CORSConfig,
    Response,
    content_types,
)

from alaav import runtime
from alaav.api import requests, sessions
from alaav.engine import closing, dispatch, fieldwork, intake, reconcile, views
from alaav.engine.errors import (
    DomainError,
    InvalidInput,
    NotAllowed,
    NotFound,
    TooBusy,
)
from alaav.sandbox import storm

# Browsers send an OPTIONS "preflight" before any POST or PUT with a JSON body.
# The HTTP API's catch-all route forwards that to this function, so the
# resolver must answer it with a 2xx, or the browser never sends the real
# request. API Gateway replaces these CORS headers with the ones in
# infra/template.yaml (AllowedOrigin), so that is where the site is restricted.
app = APIGatewayHttpResolver(
    cors=CORSConfig(allow_origin="*", allow_headers=["authorization", "content-type"], max_age=600)
)
log = Logger(service="alaav")

_MAX_REASON = 200


# -- public ------------------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True}


@app.get("/status")
def status() -> dict[str, Any]:
    return views.public_status(runtime.services())


@app.post("/reports")
def create_report() -> Response[str]:
    svc = runtime.services()
    receipt = intake.submit_report(svc, requests.new_report(_body()))
    if not receipt.merged:
        # Start the first offer round now instead of waiting for the workflow's
        # first tick. Both doing it is fine: whoever is second finds nothing to do.
        # The report is already saved, so a failure here must not fail the request.
        try:
            reconcile.tick(svc, receipt.case_id)
        except DomainError:
            log.warning("first tick failed; the workflow will pick the case up", exc_info=True)
    return _json(201, {"tracking_token": receipt.tracking_token, "merged": receipt.merged})


@app.get("/track/<token>")
def track(token: str) -> dict[str, Any]:
    return views.tracking(runtime.services(), token)


@app.post("/sandbox/storm")
def run_storm() -> Response[str]:
    svc = runtime.services()
    if not storm.allow_run(svc.table, svc.clock.now()):
        return _json(429, {"error": "slow_down", "message": "A test just ran. Try again shortly."})
    return _json(200, storm.run(svc))


# -- volunteers --------------------------------------------------------------------


@app.post("/volunteers/join")
def join() -> Response[str]:
    body = _body()
    settings = runtime.settings()
    if not sessions.codes_match(str(body.get("join_code", "")), settings.volunteer_join_code):
        raise sessions.NotSignedIn("That join code is not right.")
    svc = runtime.services()
    volunteer = fieldwork.register(svc, requests.volunteer_name(body))
    token = sessions.issue(
        settings.session_secret, volunteer.volunteer_id, sessions.VOLUNTEER, svc.clock.now()
    )
    return _json(201, {"volunteer_id": volunteer.volunteer_id, "token": token})


@app.post("/me/duty")
def set_duty() -> dict[str, Any]:
    volunteer_id = _signed_in(sessions.VOLUNTEER)
    svc = runtime.services()
    body = _body()
    if requests.flag(body, "on"):
        lat, lon = requests.position(body)
        fieldwork.go_on_duty(svc, volunteer_id, lat, lon, requests.blankets(body))
        dispatch.offer_waiting_cases(svc)
    else:
        fieldwork.go_off_duty(svc, volunteer_id)
    return views.inbox(svc, volunteer_id)


@app.put("/me/location")
def update_location() -> dict[str, Any]:
    volunteer_id = _signed_in(sessions.VOLUNTEER)
    lat, lon = requests.position(_body())
    fieldwork.ping(runtime.services(), volunteer_id, lat, lon)
    return {"ok": True}


@app.get("/me/inbox")
def inbox() -> dict[str, Any]:
    return views.inbox(runtime.services(), _signed_in(sessions.VOLUNTEER))


@app.post("/cases/<case_id>/accept")
def accept(case_id: str) -> dict[str, Any]:
    volunteer_id = _signed_in(sessions.VOLUNTEER)
    svc = runtime.services()
    dispatch.accept(svc, case_id, volunteer_id)
    return views.inbox(svc, volunteer_id)


@app.post("/cases/<case_id>/decline")
def decline(case_id: str) -> dict[str, Any]:
    volunteer_id = _signed_in(sessions.VOLUNTEER)
    svc = runtime.services()
    dispatch.decline(svc, case_id, volunteer_id)
    return views.inbox(svc, volunteer_id)


@app.post("/cases/<case_id>/arrive")
def arrive(case_id: str) -> dict[str, Any]:
    volunteer_id = _signed_in(sessions.VOLUNTEER)
    svc = runtime.services()
    fieldwork.arrive(svc, case_id, volunteer_id)
    return views.inbox(svc, volunteer_id)


@app.post("/cases/<case_id>/resolve")
def resolve(case_id: str) -> dict[str, Any]:
    volunteer_id = _signed_in(sessions.VOLUNTEER)
    svc = runtime.services()
    body = _body()
    closing.resolve(
        svc,
        case_id,
        volunteer_id,
        requests.outcome(body),
        blankets_given=requests.blankets(body, "blankets_given"),
        note=requests.text(body, "note", _MAX_REASON),
    )
    dispatch.offer_waiting_cases(svc)  # this volunteer is free again
    return views.inbox(svc, volunteer_id)


@app.post("/cases/<case_id>/hand-back")
def hand_back(case_id: str) -> dict[str, Any]:
    volunteer_id = _signed_in(sessions.VOLUNTEER)
    svc = runtime.services()
    reason = requests.text(_body(), "reason", _MAX_REASON)
    if fieldwork.hand_back(svc, case_id, volunteer_id, reason):
        dispatch.start_round(svc, case_id)
    return views.inbox(svc, volunteer_id)


# -- coordinators ------------------------------------------------------------------


@app.post("/coordinator/login")
def coordinator_login() -> dict[str, Any]:
    settings = runtime.settings()
    if not sessions.codes_match(str(_body().get("code", "")), settings.coordinator_code):
        raise sessions.NotSignedIn("That code is not right.")
    now = runtime.services().clock.now()
    token = sessions.issue(settings.session_secret, "coordinator", sessions.COORDINATOR, now)
    return {"token": token}


@app.get("/board")
def board() -> dict[str, Any]:
    _signed_in(sessions.COORDINATOR)
    return views.board(runtime.services())


@app.get("/cases/<case_id>")
def case_detail(case_id: str) -> dict[str, Any]:
    _signed_in(sessions.COORDINATOR)
    return views.case_detail(runtime.services(), case_id)


@app.post("/cases/<case_id>/cancel")
def cancel(case_id: str) -> dict[str, Any]:
    _signed_in(sessions.COORDINATOR)
    svc = runtime.services()
    closing.cancel(svc, case_id, requests.text(_body(), "reason", _MAX_REASON))
    return views.case_detail(svc, case_id)


# -- plumbing ----------------------------------------------------------------------


def _body() -> dict[str, Any]:
    try:
        body = app.current_event.json_body
    except (ValueError, TypeError):
        raise InvalidInput("The request body must be JSON.") from None
    if not isinstance(body, dict):
        raise InvalidInput("The request body must be a JSON object.")
    return body


def _signed_in(role: str) -> str:
    """Check the bearer token and its role. Returns who is calling."""
    scheme, _, token = app.current_event.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise sessions.NotSignedIn("Please sign in.")
    session = sessions.verify(
        runtime.settings().session_secret, token, runtime.services().clock.now()
    )
    if session.role != role:
        raise sessions.WrongRole("Your account cannot do this.")
    return session.subject


def _json(status: int, payload: dict[str, Any]) -> Response[str]:
    return Response(
        status_code=status,
        content_type=content_types.APPLICATION_JSON,
        body=json.dumps(payload),
    )


_STATUS_FOR = {
    NotFound: 404,
    InvalidInput: 400,
    NotAllowed: 409,  # includes AlreadyTaken and VolunteerBusy
    TooBusy: 503,
}


@app.exception_handler(DomainError)
def _domain_error(error: DomainError) -> Response[str]:
    status = next(code for kind, code in _STATUS_FOR.items() if isinstance(error, kind))
    return _json(status, {"error": error.code, "message": str(error)})


@app.exception_handler(sessions.NotSignedIn)
def _not_signed_in(error: sessions.NotSignedIn) -> Response[str]:
    return _json(401, {"error": "not_signed_in", "message": str(error)})


@app.exception_handler(sessions.WrongRole)
def _wrong_role(error: sessions.WrongRole) -> Response[str]:
    return _json(403, {"error": "wrong_role", "message": str(error)})
