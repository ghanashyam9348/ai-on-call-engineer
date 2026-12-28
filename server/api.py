"""The web API. Everything except signing in needs a session."""

import asyncio
import hashlib
import hmac
import json
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, Field
from sse_starlette import EventSourceResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent.schema import Alert
from mcp_servers.common import Service
from mcp_servers.repo import LocalRepo
from server.auth import COOKIE, SESSION, hash_token, sign_in
from server.changes import Change
from server.executor import Executor
from server.github import GitHub
from server.store import Conflict, LimitReached, Store, create_database, open_pool
from server.workflow import Investigate, Workflow

WEB = Path(__file__).parent.parent / "web" / "dist"
STREAM_S = 300  # then the browser reconnects, which checks the session again
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
    "frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class Login(BaseModel):
    name: str = Field(max_length=40)
    password: str = Field(max_length=200)


class NewIncident(BaseModel):
    request_id: UUID  # chosen by the browser, so sending it twice starts one investigation
    title: str = Field(min_length=3, max_length=200)
    service: Service


class IncomingAlert(BaseModel):
    id: str = Field(min_length=1, max_length=200)  # the same ID means the same alert
    title: str = Field(min_length=3, max_length=200)
    service: Service
    fired_at: AwareDatetime


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    digest: str = Field(pattern="^[0-9a-f]{64}$")  # of the change that was on the screen


def workflow_of(request: Request) -> Workflow:
    return request.app.state.workflow


Flow = Annotated[Workflow, Depends(workflow_of)]


async def signed_in(request: Request, flow: Flow) -> str:
    token = request.cookies.get(COOKIE)
    user = token and await flow.store.session_user(hash_token(token))
    if not user:
        raise HTTPException(401, "Sign in first.")
    return user


User = Annotated[str, Depends(signed_in)]
public = APIRouter(prefix="/api")
private = APIRouter(prefix="/api", dependencies=[Depends(signed_in)])


@public.post("/login")
async def login(body: Login, request: Request, response: Response, flow: Flow):
    try:
        token = await sign_in(flow.store, body.name, body.password)
    except PermissionError as error:
        raise HTTPException(429, "Too many failed attempts. Wait 15 minutes.") from error
    if token is None:
        raise HTTPException(401, "Wrong name or password.")
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION.total_seconds()),
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"name": body.name}


@public.post("/alerts", status_code=202)
async def receive_alert(
    body: IncomingAlert,
    request: Request,
    flow: Flow,
    authorization: Annotated[str, Header()] = "",
):
    """For monitoring systems. Sending an alert again is harmless and returns the same incident."""
    expected = request.app.state.alert_token
    if not expected:
        raise HTTPException(404, "Set ALERT_TOKEN to receive alerts.")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {expected}".encode()):
        raise HTTPException(401, "Wrong token.")
    incident_id = f"alert-{hashlib.sha256(body.id.encode()).hexdigest()[:12]}"
    alert = Alert(
        alert_id=incident_id, title=body.title, service=body.service, fired_at=body.fired_at
    )
    return await begin(flow, alert, "an alert")


async def begin(flow: Workflow, alert: Alert, started_by: str) -> dict:
    try:
        created = await flow.store.create(alert, started_by)
    except LimitReached as reason:
        raise HTTPException(429, str(reason)) from reason
    if created:
        flow.advance(alert.alert_id)
    return {"id": alert.alert_id, "new": created}


@private.post("/logout")
async def logout(request: Request, response: Response, flow: Flow):
    await flow.store.end_session(hash_token(request.cookies[COOKIE]))
    response.delete_cookie(COOKIE)
    return {}


@private.get("/me")
async def me(user: User):
    return {"name": user}


@private.get("/incidents")
async def list_incidents(flow: Flow):
    return await flow.store.incidents()


@private.post("/incidents", status_code=202)
async def start_incident(body: NewIncident, user: User, flow: Flow):
    incident_id = f"inc-{body.request_id.hex[:12]}"
    alert = Alert(
        alert_id=incident_id, title=body.title, service=body.service, fired_at=datetime.now(UTC)
    )
    return await begin(flow, alert, user)


async def existing(incident_id: str, flow: Flow) -> dict:
    incident = await flow.store.incident(incident_id)
    if incident is None:
        raise HTTPException(404, "There is no such incident.")
    return incident


Incident = Annotated[dict, Depends(existing)]


@private.get("/incidents/{incident_id}")
async def show_incident(incident: Incident, flow: Flow):
    if incident["change"]:
        change = Change(**incident["change"])
        incident["change"] = {
            "repository": change.repository,
            "base": change.base,
            "branch": change.branch,
            "title": change.title,
            "body": change.body,
            "diff": change.diff,
            "digest": change.digest,
        }
    decision = await flow.store.decision(incident["id"])
    if decision:
        decision = {k: decision[k] for k in ("approved", "user_name", "at", "digest")}
    return incident | {"decision": decision}


@private.get("/incidents/{incident_id}/events")
async def stream_events(
    incident: Incident, flow: Flow, last_event_id: Annotated[int, Header(ge=0)] = 0
):
    async def events():
        last = last_event_id
        end = time.monotonic() + STREAM_S
        while time.monotonic() < end:
            for event in await flow.store.events(incident["id"], last):
                last = event["id"]
                data = {"at": event["at"].isoformat(), "kind": event["kind"]} | event["data"]
                yield {"id": str(last), "data": json.dumps(data)}
            await asyncio.sleep(0.5)

    return EventSourceResponse(events())


@private.post("/incidents/{incident_id}/decision", status_code=202)
async def decide(incident: Incident, body: Decision, user: User, flow: Flow):
    try:
        await flow.store.decide(incident["id"], body.decision == "approve", body.digest, user)
    except Conflict as reason:
        raise HTTPException(409, str(reason)) from reason
    flow.advance(incident["id"])
    return {}


@private.post("/incidents/{incident_id}/retry", status_code=202)
async def retry(incident: Incident, user: User, flow: Flow):
    if await flow.store.retry(incident["id"], user):
        flow.advance(incident["id"])
    return {}


def create_app(
    database_url: str,
    investigate: Investigate,
    shop: LocalRepo,
    repository: str,
    github: GitHub | None,
    alert_token: str = "",
    daily_limit: int = 50,
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1"),
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        create_database(database_url)
        async with open_pool(database_url) as pool:
            store = Store(pool, daily_limit)
            executor = Executor(store, github)
            app.state.workflow = Workflow(store, investigate, shop, executor, repository)
            await app.state.workflow.start()
            yield
            await app.state.workflow.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.alert_token = alert_token

    @app.middleware("http")
    async def protect(request: Request, call_next):
        # A page of another site must not be able to act with this site's cookie.
        # Alerts come from programs, which send a token and no cookie.
        if request.method not in ("GET", "HEAD") and request.url.path != "/api/alerts":
            origin = urlsplit(request.headers.get("origin", ""))
            if not origin.netloc or origin.netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Request from another site."}, 403)
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    app.include_router(public)
    app.include_router(private)
    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True))
    return app
