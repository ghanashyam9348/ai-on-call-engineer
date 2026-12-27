from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

FAULT_TYPES = {
    "connection_leak": "database connections are taken and not given back",
    "wrong_address": "a service is configured with a wrong host or port",
    "missing_reference_data": "code needs a value that its data or configuration lacks",
    "slow_external_provider": "something outside the shop responds slowly",
    "lock_contention": "another session holds database rows that requests need",
    "memory_leak": "memory grows until requests are rejected",
    "traffic_overload": "far more requests than usual",
    "authentication_failure": "expired or wrong credentials or certificates",
    "disk_full": "no storage space left",
    "code_error": "a bug that fits none of the types above",
    "no_fault": "checked, and the shop is healthy",
    "unknown": "the evidence does not settle the cause",
}


class Alert(BaseModel):
    alert_id: str
    title: str
    service: str
    fired_at: datetime


class Evidence(BaseModel):
    evidence_id: str = Field(
        description="A log_id, evidence_id, deploy_id, commit or passage_id exactly as returned."
    )
    claim: str = Field(description="What it shows, in one sentence.")


Component = Literal["orders", "inventory", "payments", "none", "unknown"]
FaultType = Literal[tuple(FAULT_TYPES)]


class OtherFault(BaseModel):
    component: Component
    fault_type: FaultType


class Report(BaseModel):
    """The result of an investigation."""

    summary: str = Field(description="Cause and effect in two or three plain sentences.")
    component: Component = Field(
        description="The service where the fault is, which may not be the one that alerted. For an "
        "outside provider, the service that calls it. 'none' if there is no fault."
    )
    fault_type: FaultType = Field(
        description="; ".join(f"{name}: {meaning}" for name, meaning in FAULT_TYPES.items())
    )
    other_faults: list[OtherFault] = Field(
        default=[],
        description="Further faults with their own separate cause. Usually empty. Never list "
        "knock-on effects of the main fault.",
    )
    started_at: str | None = Field(description="When the errors began, ISO 8601.")
    evidence: list[Evidence] = Field(description="The two to five strongest pieces.")
    suspect_deploy_id: str | None = Field(
        description="The deploy that caused the fault, only if its diff explains the errors."
    )
    action: Literal["rollback", "config_change", "operator_action", "contact_provider", "none"] = (
        Field(description="rollback undoes a deploy; operator_action is work outside the code.")
    )
    action_detail: str = Field(description="What exactly to do, for a person to approve.")
    ruled_out: list[str] = Field(description="Other explanations checked, and why they fail.")
    not_checked: list[str] = Field(description="Anything that could not be checked.")
