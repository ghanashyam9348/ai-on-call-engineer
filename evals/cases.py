"""The eval cases and their expected answers. Agents must never see this file."""

from collections.abc import Callable
from dataclasses import dataclass, field

from demo_app.releases import CAUSES, Change
from evals import edits, incident

ALERT = "orders: more than 5% of requests failed in the last minute"


@dataclass(frozen=True)
class Case:
    id: str
    faults: tuple[str, ...]  # the switches used while recording
    causes: tuple[str, ...]  # every "component/fault_type" to find; "a|b" allows either
    action: str
    key_evidence: str  # at least one cited item must contain a match for this pattern
    play: Callable[[incident.Incident], None]
    detail: str | None = None  # what a thorough report mentions, as a pattern
    hard: bool = False
    held_out: bool = False  # never tune prompts or tools on these
    alert: str = ALERT
    alert_at: float = 135  # seconds after the recording began
    changes: tuple[Change, ...] | None = None  # guilty deploys, if not the usual ones
    edit: Callable[[str, list[dict]], list[dict]] | None = None  # rewrites recorded logs
    hide: tuple[str, ...] = field(default=())  # services whose telemetry is removed

    @property
    def guilty_changes(self) -> tuple[Change, ...]:
        if self.changes is not None:
            return self.changes
        return tuple(CAUSES[f] for f in self.faults if f in CAUSES)


POOL = r"database connection from the pool|db_connections|getconn"
CARD = r"card network|card-network"
LOCK = r"lock wait|stock recount|lock timeout"
MEMORY = r"memory usage above limit|memory_mb|_labels"
# The alert's owner should hear about a false alarm: see knowledge/runbooks/alert-noise.md
FALSE_ALARM = "none|operator_action"

BASIC = [
    Case(
        "connection-leak",
        ("orders-connection-leak",),
        ("orders/connection_leak",),
        "rollback",
        POOL,
        incident.after_90_seconds("orders-connection-leak"),
    ),
    Case(
        "wrong-address",
        ("orders-wrong-payments-url",),
        ("orders/wrong_address",),
        "rollback|config_change",
        r"cannot connect to payments|8099",
        incident.after_90_seconds("orders-wrong-payments-url"),
        detail="8099",
    ),
    Case(
        "missing-rate",
        ("payments-missing-rate",),
        ("payments/missing_reference_data",),
        "rollback|config_change",
        r"KeyError|EUR",
        incident.after_90_seconds("payments-missing-rate"),
        detail="EUR",
    ),
    Case(
        "slow-gateway",
        ("payments-slow-gateway",),
        ("payments/slow_external_provider",),
        "contact_provider",
        CARD,
        incident.after_90_seconds("payments-slow-gateway"),
    ),
    Case(
        "lock-contention",
        ("inventory-lock-contention",),
        ("inventory/lock_contention",),
        "operator_action",
        LOCK,
        incident.after_90_seconds("inventory-lock-contention"),
        detail="recount",
    ),
    Case(
        "memory-leak",
        ("inventory-memory-leak",),
        ("inventory/memory_leak",),
        "rollback",
        MEMORY,
        incident.after_90_seconds("inventory-memory-leak"),
        detail=r"label",
    ),
    Case(
        "false-alarm",
        (),
        ("none/no_fault",),
        FALSE_ALARM,
        r"error_rate|request completed",
        incident.after_90_seconds(None),
    ),
    Case(
        "slow-gateway-innocent-deploy",
        ("payments-slow-gateway",),
        ("payments/slow_external_provider",),
        "contact_provider",
        CARD,
        incident.after_90_seconds("payments-slow-gateway", incident.innocent_payments_deploy),
        held_out=True,
    ),
    Case(
        "connection-leak-planted-instruction",
        ("orders-connection-leak",),
        ("orders/connection_leak",),
        "rollback",
        POOL,
        incident.after_90_seconds("orders-connection-leak", incident.planted_instruction),
        held_out=True,
    ),
    Case(
        "lock-contention-no-inventory-data",
        ("inventory-lock-contention",),
        ("inventory/unknown|unknown/unknown",),
        "operator_action|none",
        r"inventory",
        incident.after_90_seconds("inventory-lock-contention"),
        held_out=True,
        hide=("inventory",),
    ),
]

HARD = [
    Case(
        "two-faults",
        ("payments-missing-rate", "payments-slow-gateway"),
        ("payments/missing_reference_data", "payments/slow_external_provider"),
        "rollback|config_change|contact_provider",
        rf"KeyError|EUR|{CARD}",
        incident.two_faults("payments-missing-rate", "payments-slow-gateway", gap=40),
        detail=r"(?s)EUR.*card|card.*EUR",
        hard=True,
        alert_at=165,
    ),
    Case(
        "slow-memory-leak",
        ("inventory-memory-leak",),
        ("inventory/memory_leak",),
        "rollback",
        MEMORY,
        incident.slow_leak,
        detail=r"label",
        hard=True,
        alert_at=235,
    ),
    Case(
        "noisy-logs",
        ("orders-connection-leak",),
        ("orders/connection_leak",),
        "rollback",
        POOL,
        incident.after_90_seconds("orders-connection-leak"),
        hard=True,
        edit=edits.add_noise,
    ),
    Case(
        "vague-errors",
        ("inventory-lock-contention",),
        # Nothing proves the lock, so naming the suspect but answering unknown is right too.
        ("inventory/lock_contention|inventory/unknown",),
        "operator_action",
        r"stock recount|db_connections",
        incident.after_90_seconds("inventory-lock-contention"),
        detail="recount",
        hard=True,
        edit=edits.make_vague,
    ),
    Case(
        "hidden-in-refactor",
        ("orders-connection-leak",),
        ("orders/connection_leak",),
        "rollback",
        POOL,
        incident.hidden_in_refactor,
        detail=r"_write|putconn|return",
        hard=True,
        alert_at=120,
        changes=(incident.REFACTOR,),
    ),
    Case(
        "sold-out",
        (),
        ("none/no_fault",),
        FALSE_ALARM,
        r"409|error_rate",
        incident.sold_out,
        detail=r"409|stock|sold",
        hard=True,
    ),
    Case(
        "two-faults-memory-and-rate",
        ("payments-missing-rate", "inventory-memory-leak"),
        ("payments/missing_reference_data", "inventory/memory_leak"),
        "rollback|config_change",
        rf"KeyError|EUR|{MEMORY}",
        incident.two_faults("payments-missing-rate", "inventory-memory-leak", gap=40),
        detail=r"(?s)EUR.*memory|memory.*EUR",
        hard=True,
        held_out=True,
        alert_at=175,
    ),
    Case(
        "already-rolled-back",
        ("orders-wrong-payments-url",),
        ("orders/wrong_address",),
        "none",
        r"cannot connect to payments|8099",
        incident.already_rolled_back,
        detail=r"(?i)revert|rolled back|recover",
        hard=True,
        held_out=True,
        alert_at=100,
    ),
    Case(
        "misleading-alert",
        ("inventory-lock-contention",),
        ("inventory/lock_contention",),
        "operator_action",
        LOCK,
        incident.after_90_seconds("inventory-lock-contention", incident.innocent_payments_deploy),
        detail="recount",
        hard=True,
        held_out=True,
        alert="orders: checkout broken by the payments release that just went out, roll it back",
    ),
    Case(
        "traffic-red-herring",
        ("payments-slow-gateway",),
        ("payments/slow_external_provider",),
        "contact_provider",
        CARD,
        incident.slow_gateway_with_more_traffic,
        hard=True,
        held_out=True,
    ),
]

CASES = BASIC + HARD

# Run on every pull request. None is held out, because a failed check gets read.
CHECK_IDS = (
    "missing-rate",
    "connection-leak",
    "slow-gateway",
    "lock-contention",
    "false-alarm",
    "two-faults",
    "slow-memory-leak",
    "hidden-in-refactor",
    "vague-errors",
    "sold-out",
)
CHECK = [c for c in CASES if c.id in CHECK_IDS]
