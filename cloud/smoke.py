"""Check a version that was just deployed.

python -m cloud.smoke staging URL VERSION      also signs in and investigates (about 2 cents)
python -m cloud.smoke production URL VERSION   changes nothing and costs nothing
python -m cloud.smoke executor URL VERSION
"""

import os
import sys
import time
import uuid

import httpx

WAIT_S = 15 * 60  # Render gives up on a new version after 15 minutes


def wait_for(client: httpx.Client, path: str, version: str, wait_s: float = WAIT_S):
    end = time.monotonic() + wait_s
    seen = "no answer"
    while time.monotonic() < end:
        try:
            answer = client.get(path)
            seen = answer.json().get("version") if answer.is_success else answer.status_code
        except (httpx.HTTPError, ValueError):
            seen = "no answer"
        if seen == version:
            print("The new version answers")
            return
        time.sleep(5)
    raise SystemExit(f"Version {version} did not appear; the last answer was: {seen}")


def expect(what: str, found, wanted):
    if found != wanted:
        raise SystemExit(f"{what}: expected {wanted}, found {found}")
    print(f"{what}: {found}")


def check_page(client: httpx.Client):
    expect("The page loads", "On-call engineer" in client.get("/").text, True)
    expect("Without signing in", client.get("/api/incidents").status_code, 401)


def check_investigation(client: httpx.Client, password: str):
    login = {"name": "smoke-test", "password": password}
    expect("Signing in", client.post("/api/login", json=login).status_code, 200)
    cookies = list(client.cookies.jar)
    if client.base_url.scheme == "https":
        expect("The cookie is for HTTPS only", all(c.secure for c in cookies), True)
    body = {"request_id": str(uuid.uuid4()), "title": "smoke test", "service": "orders"}
    answer = client.post("/api/incidents", json=body | {"recording": "amber"})
    expect("Starting an investigation", answer.status_code, 202)
    path = f"/api/incidents/{answer.json()['id']}"
    end = time.monotonic() + 330
    while (incident := client.get(path).json())["status"] == "investigating":
        if time.monotonic() > end:
            raise SystemExit("The investigation did not finish")
        time.sleep(3)
    print(f"Investigation: {incident['usage']}, {incident['note']}")
    expect("Status", incident["status"], "awaiting_approval")
    expect("Cause", incident["report"]["fault_type"], "missing_reference_data")
    decision = {"decision": "reject", "digest": incident["change"]["digest"]}
    expect("Rejecting", client.post(f"{path}/decision", json=decision).status_code, 202)


def main():
    kind, url, version = sys.argv[1:]
    url = url.rstrip("/")
    with httpx.Client(base_url=url, headers={"Origin": url}, timeout=90) as client:
        if kind == "executor":
            wait_for(client, "/health", version)
            body = {"approval_id": str(uuid.uuid4())}
            expect("Without a token", client.post("/pull-requests", json=body).status_code, 401)
            return
        wait_for(client, "/api/health", version)
        check_page(client)
        if kind == "staging":
            check_investigation(client, os.environ["SMOKE_PASSWORD"])


if __name__ == "__main__":
    main()
