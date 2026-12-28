from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4


@dataclass(frozen=True)
class IntegrationEvent:
    event_id: str
    event_type: str
    occurred_at: str
    payload: dict
    correlation_id: str | None = None
    schema_version: int = 1

    @classmethod
    def create(
        cls, event_type: str, payload: dict, correlation_id: str | None = None
    ) -> "IntegrationEvent":
        return cls(
            event_id=str(uuid4()),
            event_type=event_type,
            occurred_at=datetime.now(timezone.utc).isoformat(),
            payload=payload,
            correlation_id=correlation_id,
        )

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "schema_version": self.schema_version,
            "occurred_at": self.occurred_at,
            "payload": self.payload,
            **({"correlation_id": self.correlation_id} if self.correlation_id else {}),
        }

    @classmethod
    def from_dict(cls, value: dict) -> "IntegrationEvent":
        event = cls(
            event_id=str(value["event_id"]),
            event_type=str(value["event_type"]),
            schema_version=int(value["schema_version"]),
            occurred_at=str(value["occurred_at"]),
            payload=dict(value["payload"]),
            correlation_id=value.get("correlation_id"),
        )
        if event.schema_version != 1:
            raise ValueError(f"Unsupported event schema version: {event.schema_version}")
        if not event.event_id or not event.event_type:
            raise ValueError("event_id and event_type are required")
        return event
