"""Retrieval test set. Written before any score was seen; do not reword a question to pass."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Question:
    query: str
    # Sections that answer it, any of which is right. Empty: nothing in the library helps.
    answers: tuple[str, ...] = ()


QUESTIONS = [
    Question(
        "PoolTimeout: couldn't get a connection after 2.00 sec, few requests per second",
        ("runbooks/connection-pool#tell-a-leak-from-overload", "runbooks/connection-pool#symptoms"),
    ),
    Question(
        "used connections go up one at a time and never come down",
        ("runbooks/connection-pool#tell-a-leak-from-overload",),
    ),
    Question(
        "should we just make the pool bigger",
        ("runbooks/connection-pool#fix",),
    ),
    Question(
        "pool exhausted while a big promotion is running",
        ("incidents/2026-03-spring-sale#cause", "incidents/2026-03-spring-sale#what-happened"),
    ),
    Question(
        "checkout slow at the same time every weekday morning",
        ("incidents/2026-04-report-export#what-happened",),
    ),
    Question(
        "canceling statement due to lock timeout while updating tuple",
        ("runbooks/lock-waits#symptoms", "runbooks/lock-waits#find-the-blocker"),
    ),
    Question(
        "how do I see who is holding the rows",
        ("runbooks/lock-waits#find-the-blocker",),
    ),
    Question(
        "will reverting the deploy help if another session blocks our updates",
        ("runbooks/lock-waits#fix",),
    ),
    Question(
        "forgot to commit in a psql window",
        ("incidents/2026-05-price-update#cause", "runbooks/lock-waits#find-the-blocker"),
    ),
    Question(
        "query got slower month after month, sequential scan",
        ("runbooks/slow-queries#diagnose", "runbooks/slow-queries#symptoms"),
    ),
    Question(
        "RSS keeps climbing after new version, OOM killed",
        ("runbooks/memory#symptoms", "incidents/2026-09-image-cache#what-happened"),
    ),
    Question(
        "heap grows linearly with number of calls handled",
        ("runbooks/memory#tell-growth-from-a-spike", "incidents/2026-09-image-cache#lessons"),
    ),
    Question(
        "can we give the container more RAM instead",
        ("runbooks/memory#fix",),
    ),
    Question(
        "ECONNREFUSED to a service that looks fine",
        (
            "runbooks/unreachable-dependency#diagnose",
            "runbooks/unreachable-dependency#symptoms",
            "incidents/2026-08-region-move#what-happened",
        ),
    ),
    Question(
        "downstream gets zero traffic but upstream returns 502",
        (
            "runbooks/unreachable-dependency#symptoms",
            "runbooks/unreachable-dependency#diagnose",
            "incidents/2026-08-region-move#what-happened",
            "incidents/2026-08-region-move#lessons",
        ),
    ),
    Question(
        "old hostname left in settings",
        ("incidents/2026-08-region-move#cause", "runbooks/unreachable-dependency#fix"),
    ),
    Question(
        "504 upstream, but the callee logs 200 after four seconds",
        ("runbooks/slow-dependency#symptoms",),
    ),
    Question(
        "third party API latency, who do we contact",
        ("runbooks/slow-dependency#fix",),
    ),
    Question(
        "acquirer degraded right after we shipped a new version",
        (
            "incidents/2026-06-provider-outage#what-happened",
            "incidents/2026-06-provider-outage#cause",
            "incidents/2026-06-provider-outage#lessons",
        ),
    ),
    Question(
        "customer billed two times for one basket",
        (
            "runbooks/uncertain-payments#why-it-matters",
            "runbooks/uncertain-payments#prevent-it",
            "incidents/2026-06-provider-outage#lessons",
        ),
    ),
    Question(
        "no reply from charge call, is it safe to retry",
        ("runbooks/uncertain-payments#why-it-matters", "runbooks/uncertain-payments#what-to-do"),
    ),
    Question(
        "KeyError on dictionary lookup, only a third of requests affected",
        ("runbooks/reference-data#symptoms", "runbooks/reference-data#diagnose"),
    ),
    Question(
        "deliveries to a single destination are broken",
        ("incidents/2026-07-tax-table#what-happened", "runbooks/reference-data#symptoms"),
    ),
    Question(
        "entry disappeared from the config file in the last version",
        ("runbooks/reference-data#diagnose", "runbooks/reference-data#fix"),
    ),
    Question(
        "10x requests per second, everything saturated",
        ("runbooks/traffic-spike#symptoms",),
    ),
    Question(
        "retry storm from one consumer",
        ("runbooks/traffic-spike#diagnose", "runbooks/traffic-spike#fix"),
    ),
    Question(
        "x509 validity period ended",
        ("runbooks/certificates#symptoms", "runbooks/certificates#fix"),
    ),
    Question(
        "unauthorized responses started at 00:00 sharp",
        (
            "incidents/2026-10-expired-token#what-happened",
            "incidents/2026-10-expired-token#cause",
            "runbooks/certificates#symptoms",
        ),
    ),
    Question(
        "ENOSPC, inserts rejected but selects ok",
        ("runbooks/disk-space#symptoms",),
    ),
    Question(
        "is the most recent deployment always to blame",
        ("runbooks/rollback#when-to-roll-back",),
    ),
    Question(
        "reverting when the schema was migrated",
        ("runbooks/rollback#steps",),
    ),
    Question(
        "pager went off, dashboards all green",
        (
            "runbooks/alert-noise#check-it-is-really-healthy",
            "runbooks/alert-noise#likely-reasons",
            "runbooks/alert-noise#what-to-do",
        ),
    ),
    Question(
        "error percentage jumps when almost nobody is shopping",
        ("incidents/2026-11-short-window#cause", "runbooks/alert-noise#likely-reasons"),
    ),
    # Nothing in the library covers these.
    Question("websocket clients disconnect when the browser tab sleeps"),
    Question("kafka consumer lag growing on one partition"),
    Question("css layout broken on mobile safari"),
    Question("dns zone transfer refused by secondary nameserver"),
    Question("gpu driver crash during model training"),
]
