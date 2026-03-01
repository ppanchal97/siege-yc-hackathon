import hashlib
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional


class Severity(str, Enum):
    """Vulnerability severity levels."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class Finding:
    """A security vulnerability finding.

    Dataclass representing a discovered vulnerability.

    Attributes:
        id: Unique identifier for this finding.
        title: Brief vulnerability title.
        severity: Severity level of the vulnerability.
        description: Detailed description of the vulnerability.
        evidence: Code snippets or proof of the vulnerability.
        remediation: Recommended fix for the vulnerability.
        cwe_id: Common Weakness Enumeration ID (e.g., "CWE-79").
        location: File path and line number (e.g., "src/auth.py:42").
        file_path: Extracted file path for PR inline comments.
        line_start: Starting line number for PR inline comments.
        line_end: Ending line number for PR inline comments.
    """

    id: str
    title: str
    severity: Severity
    description: str
    evidence: str = ""
    remediation: str = ""
    cwe_id: Optional[str] = None
    location: Optional[str] = None
    file_path: Optional[str] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    # Fingerprinting fields for baseline comparison
    vuln_type: str = ""
    method: Optional[str] = None
    parameter: Optional[str] = None
    fingerprint: Optional[str] = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Finding":
        """Create a Finding from a dictionary.

        Args:
            data: Dictionary with finding fields.

        Returns:
            Finding instance.

        Raises:
            ValueError: If required fields are missing.
            KeyError: If severity value is invalid.
        """
        required = ["id", "title", "severity", "description"]
        for field in required:
            if field not in data:
                raise ValueError(f"Missing required field: {field}")

        # Parse severity
        severity_str = data["severity"].lower()
        try:
            severity = Severity(severity_str)
        except ValueError:
            raise ValueError(f"Invalid severity: {severity_str}")

        return cls(
            id=data["id"],
            title=data["title"],
            severity=severity,
            description=data["description"],
            evidence=data.get("evidence", ""),
            remediation=data.get("remediation", ""),
            cwe_id=data.get("cwe_id"),
            location=data.get("location"),
            file_path=data.get("file_path"),
            line_start=data.get("line_start"),
            line_end=data.get("line_end"),
            vuln_type=data.get("vuln_type", ""),
            method=data.get("method"),
            parameter=data.get("parameter"),
            fingerprint=data.get("fingerprint"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary representation.

        Returns:
            Dictionary with all finding fields.
        """
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity.value,
            "description": self.description,
            "evidence": self.evidence,
            "remediation": self.remediation,
            "cwe_id": self.cwe_id,
            "location": self.location,
            "file_path": self.file_path,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "vuln_type": self.vuln_type,
            "method": self.method,
            "parameter": self.parameter,
            "fingerprint": self.fingerprint,
        }

    def compute_fingerprint(self) -> str:
        """Compute a stable fingerprint for baseline comparison.

        The fingerprint is a SHA-256 hash of: vuln_type|path|method|param|cwe.
        This allows matching findings across runs even if details change.

        Returns:
            SHA-256 fingerprint string.
        """
        # Use vuln_type from title if not set explicitly
        vuln_type = self.vuln_type or self.title

        # Normalize the path (use file_path or extract from location)
        path = self.file_path or ""
        if not path and self.location:
            # Extract path portion from location (e.g., "file.py:42" -> "file.py")
            match = re.match(r"^(.+?)(?::\d+)?$", self.location)
            if match:
                path = match.group(1)

        # Build fingerprint components
        components = [
            vuln_type.lower().strip(),
            path.lower().strip(),
            (self.method or "").lower().strip(),
            (self.parameter or "").lower().strip(),
            (self.cwe_id or "").lower().strip(),
        ]

        # Create stable hash
        fingerprint_input = "|".join(components)
        fingerprint = hashlib.sha256(fingerprint_input.encode()).hexdigest()

        self.fingerprint = fingerprint
        return fingerprint

    def with_parsed_location(self) -> "Finding":
        """Return a new Finding with file_path/line_start/line_end parsed from location.

        Parses location formats like:
        - "/path/to/file.py:42"
        - "/path/to/file.py:42-50"
        - "file.py:42"

        Returns:
            New Finding with parsed location fields, or self if already parsed or no location.
        """
        # Already parsed or no location to parse
        if self.file_path is not None or self.location is None:
            return self

        # Match patterns: "path:line" or "path:line-line"
        match = re.match(r"^(.+):(\d+)(?:-(\d+))?$", self.location)
        if not match:
            return self

        file_path = match.group(1)
        line_start = int(match.group(2))
        line_end = int(match.group(3)) if match.group(3) else line_start

        # Strip sandbox path prefix if present
        sandbox_prefixes = ["/home/sandbox/", "/home/sandbox/target/"]
        for prefix in sandbox_prefixes:
            if file_path.startswith(prefix):
                file_path = file_path[len(prefix):]
                break

        return Finding(
            id=self.id,
            title=self.title,
            severity=self.severity,
            description=self.description,
            evidence=self.evidence,
            remediation=self.remediation,
            cwe_id=self.cwe_id,
            location=self.location,
            file_path=file_path,
            line_start=line_start,
            line_end=line_end,
            vuln_type=self.vuln_type,
            method=self.method,
            parameter=self.parameter,
            fingerprint=self.fingerprint,
        )
