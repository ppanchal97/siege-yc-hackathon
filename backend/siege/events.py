from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class EventType(str, Enum):
    SCREENSHOT = "screenshot"
    TOOL_CALL = "tool_call"
    AGENT_TEXT = "agent_text"
    AGENT_THINKING = "agent_thinking"
    VULNERABILITY_FOUND = "vulnerability_found"
    MEMORY_WRITE = "memory_write"
    MEMORY_READ = "memory_read"
    PLAN_GENERATED = "plan_generated"
    AGENT_STATUS = "agent_status"
    RUN_STATUS = "run_status"


@dataclass
class SiegeEvent:
    agent_id: str
    event_type: str
    payload: dict[str, Any]
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        return asdict(self)
