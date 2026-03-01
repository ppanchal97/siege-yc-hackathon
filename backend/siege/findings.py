from dataclasses import dataclass
from enum import Enum
from typing import Any


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class Finding:
    id: str
    title: str
    severity: str
    category: str
    description: str
    evidence: str = ""
    remediation: str = ""
    cwe_id: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Finding":
        return cls(
            id=data.get("id", ""),
            title=data.get("title", ""),
            severity=data.get("severity", "medium"),
            category=data.get("category", ""),
            description=data.get("description", ""),
            evidence=data.get("evidence", ""),
            remediation=data.get("remediation", ""),
            cwe_id=data.get("cwe_id", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity,
            "category": self.category,
            "description": self.description,
            "evidence": self.evidence,
            "remediation": self.remediation,
            "cwe_id": self.cwe_id,
        }
