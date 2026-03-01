from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from .finding import Finding


class AttackRunStatus(str, Enum):
    """High-level status of an attack run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Stage(str, Enum):
    """Detailed stage of attack run progress."""

    PENDING = "pending"
    ACQUIRING_SANDBOX = "acquiring_sandbox"
    CLONING = "cloning"
    SETTING_UP = "setting_up"
    ATTACKING = "attacking"
    RELEASING_SANDBOX = "releasing_sandbox"
    COMPLETE = "complete"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TriggerType(str, Enum):
    """How the attack run was triggered."""

    MANUAL = "manual"  # User manually started via API/UI
    PR = "pr"  # Triggered by pull request
    WEBHOOK = "webhook"  # Triggered by generic webhook


@dataclass
class AttackRun:
    """Represents a security attack run against a repository.

    Tracks the full lifecycle from creation through completion,
    including progress stages, timing, and discovered findings.

    Attributes:
        id: Unique identifier (UUID).
        workspace_id: ID of the workspace being attacked.
        repo_url: Git repository URL being attacked.
        commit_sha: Specific commit being analyzed.
        created_at: When the attack run was created.
        status: High-level status (PENDING, RUNNING, COMPLETE, FAILED).
        stage: Detailed progress stage.
        trigger_type: How the attack was triggered (manual, pr, webhook).
        github_owner: GitHub repository owner (for PR context).
        github_repo: GitHub repository name (for PR context).
        pr_number: Pull request number (for PR context).
        sandbox_id: ID of the sandbox being used (if acquired).
        findings: List of discovered vulnerabilities.
        error_message: Error details if failed.
        started_at: When execution started.
        completed_at: When execution finished.
        target_url: URL of running application.
        setup_notes: Notes from setup phase.
    """

    id: str
    repo_url: str
    commit_sha: str
    created_at: datetime
    organization_id: str = ""  # Clerk organization ID for multi-tenancy
    workspace_id: str = ""
    status: AttackRunStatus = AttackRunStatus.PENDING
    stage: Stage = Stage.PENDING
    trigger_type: TriggerType = TriggerType.MANUAL
    github_owner: Optional[str] = None
    github_repo: Optional[str] = None
    pr_number: Optional[int] = None
    check_run_id: Optional[int] = None
    sandbox_id: Optional[str] = None
    findings: list[Finding] = field(default_factory=list)
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    target_url: Optional[str] = None
    setup_notes: Optional[str] = None
    # Baseline comparison results
    analyzed_files: list[str] = field(default_factory=list)
    existing_findings_count: int = 0
    fixed_findings_count: int = 0
    has_baseline: bool = False
    # Fixed findings details for PR comment display (list of {title, severity, path})
    fixed_findings_details: list[dict[str, Any]] = field(default_factory=list)
    # Whether app failed to start (fell back to static-only analysis)
    app_failed_to_start: bool = False

    @property
    def is_complete(self) -> bool:
        """Whether the attack run has finished (success, failure, or cancelled)."""
        return self.status in (
            AttackRunStatus.COMPLETE,
            AttackRunStatus.FAILED,
            AttackRunStatus.CANCELLED,
        )

    @property
    def is_running(self) -> bool:
        """Whether the attack run is currently executing."""
        return self.status == AttackRunStatus.RUNNING

    @property
    def duration_seconds(self) -> Optional[float]:
        """Duration of the attack run in seconds, if completed."""
        if self.started_at and self.completed_at:
            return (self.completed_at - self.started_at).total_seconds()
        return None

    @property
    def findings_by_severity(self) -> dict[str, list[Finding]]:
        """Group findings by severity level."""
        result: dict[str, list[Finding]] = {
            "critical": [],
            "high": [],
            "medium": [],
            "low": [],
            "info": [],
        }
        for finding in self.findings:
            result[finding.severity.value].append(finding)
        return result

    @property
    def critical_count(self) -> int:
        """Number of critical severity findings."""
        return len(self.findings_by_severity["critical"])

    @property
    def high_count(self) -> int:
        """Number of high severity findings."""
        return len(self.findings_by_severity["high"])

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary representation for MongoDB storage.

        Returns:
            Dictionary with all attack run fields.
        """
        return {
            "_id": self.id,
            "organization_id": self.organization_id,
            "workspace_id": self.workspace_id,
            "repo_url": self.repo_url,
            "commit_sha": self.commit_sha,
            "created_at": self.created_at,
            "status": self.status.value,
            "stage": self.stage.value,
            "trigger_type": self.trigger_type.value,
            "github_owner": self.github_owner,
            "github_repo": self.github_repo,
            "pr_number": self.pr_number,
            "check_run_id": self.check_run_id,
            "sandbox_id": self.sandbox_id,
            "findings": [f.to_dict() for f in self.findings],
            "error_message": self.error_message,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "target_url": self.target_url,
            "setup_notes": self.setup_notes,
            "analyzed_files": self.analyzed_files,
            "existing_findings_count": self.existing_findings_count,
            "fixed_findings_count": self.fixed_findings_count,
            "has_baseline": self.has_baseline,
            "fixed_findings_details": self.fixed_findings_details,
            "app_failed_to_start": self.app_failed_to_start,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AttackRun":
        """Create AttackRun from dictionary (e.g., from MongoDB).

        Args:
            data: Dictionary with attack run fields.

        Returns:
            AttackRun instance.
        """
        findings = [Finding.from_dict(f) for f in data.get("findings", [])]

        # Parse trigger_type with fallback for existing data
        trigger_type_str = data.get("trigger_type", "manual")
        try:
            trigger_type = TriggerType(trigger_type_str)
        except ValueError:
            trigger_type = TriggerType.MANUAL

        return cls(
            id=data["_id"],
            repo_url=data["repo_url"],
            commit_sha=data["commit_sha"],
            created_at=data["created_at"],
            organization_id=data.get("organization_id", ""),
            workspace_id=data.get("workspace_id", ""),
            status=AttackRunStatus(data["status"]),
            stage=Stage(data["stage"]),
            trigger_type=trigger_type,
            github_owner=data.get("github_owner"),
            github_repo=data.get("github_repo"),
            pr_number=data.get("pr_number"),
            check_run_id=data.get("check_run_id"),
            sandbox_id=data.get("sandbox_id"),
            findings=findings,
            error_message=data.get("error_message"),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            target_url=data.get("target_url"),
            setup_notes=data.get("setup_notes"),
            analyzed_files=data.get("analyzed_files", []),
            existing_findings_count=data.get("existing_findings_count", 0),
            fixed_findings_count=data.get("fixed_findings_count", 0),
            has_baseline=data.get("has_baseline", False),
            fixed_findings_details=data.get("fixed_findings_details", []),
            app_failed_to_start=data.get("app_failed_to_start", False),
        )
