import json
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.models.alert import AlertSeverity


MAX_ALERT_CHARS = 256_000
MAX_NESTING = 50
MAX_IOCS = 200


def _without_nulls(value: Any) -> Any:
    """Windows data can contain null characters, which PostgreSQL cannot store."""
    return value.replace("\x00", "") if isinstance(value, str) else value


Name = Annotated[str, BeforeValidator(_without_nulls), Field(max_length=255)]
# Above the longest Windows command line (32,767), so padding a command cannot hide an alert.
LongText = Annotated[str, BeforeValidator(_without_nulls), Field(max_length=50_000)]


def _nested_deeper_than(value: Any, levels: int) -> bool:
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return levels == 0 or any(_nested_deeper_than(child, levels - 1) for child in children)


class EDRIndicator(BaseModel):
    type: Name
    value: LongText


class EDRAlertIn(BaseModel):
    alert_id: Name | None = None
    title: Name = Field(min_length=3)
    description: LongText | None = None
    severity: AlertSeverity = AlertSeverity.MEDIUM
    category: Annotated[Name, Field(min_length=2, max_length=120)] = "Endpoint Detection"
    event_type: Name | None = None
    device_id: Name | None = None
    endpoint_id: Name | None = None
    hostname: Name | None = None
    platform: Name | None = None
    os_version: Name | None = None
    app_version: Name | None = None
    username: Name | None = None
    process_name: Name | None = None
    package_name: Name | None = None
    command_line: LongText | None = None
    file_hash: Name | None = None
    src_ip: Name | None = None
    dst_ip: Name | None = None
    network_protocol: Name | None = None
    action_taken: Name | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    is_rooted_or_jailbroken: bool | None = None
    iocs: list[EDRIndicator] = Field(default=[], max_length=MAX_IOCS)
    raw_event: dict = {}

    @model_validator(mode="before")
    @classmethod
    def _check_size(cls, data: Any) -> Any:
        if _nested_deeper_than(data, MAX_NESTING):
            raise ValueError(f"alert is nested more than {MAX_NESTING} levels deep")
        # allow_nan=False also refuses NaN and Infinity, which are not valid JSON.
        if len(json.dumps(data, ensure_ascii=False, allow_nan=False, default=str)) > MAX_ALERT_CHARS:
            raise ValueError(f"alert is larger than {MAX_ALERT_CHARS} characters")
        return data

    @field_validator("raw_event")
    @classmethod
    def _check_lists(cls, raw_event: dict) -> dict:
        for field in ("triggered_rules", "mitre_techniques", "remediation"):
            value = raw_event.get(field)
            if value is not None and not (
                isinstance(value, list) and all(isinstance(item, str | int | float) for item in value)
            ):
                raise ValueError(f"{field} must be a list of text values")
        return raw_event


class EDRAlertBatch(BaseModel):
    # Each item is checked as an EDRAlertIn on its own, so one bad alert cannot reject the rest.
    alerts: list[Any] = Field(min_length=1, max_length=500, description="Items as in the single alert endpoint")


class EDRRejectedAlert(BaseModel):
    index: int
    error: str


class EDRIngestResult(BaseModel):
    created: int
    updated: int = 0
    alert_ids: list[str]
    rejected: list[EDRRejectedAlert] = []
