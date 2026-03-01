from datetime import datetime

from pydantic import BaseModel, Field


class CreateAttackRunRequest(BaseModel):
    """Request to create a new attack run."""

    workspace_id: str = Field(description="ID of the workspace to attack")
    repo_url: str = Field(description="Git repository URL")
    commit_sha: str = Field(description="Commit SHA or branch to analyze")

    # PR context (optional, for PR-triggered attacks)
    trigger_type: str = Field(default="manual", description="Trigger type: 'manual', 'pr', or 'webhook'")
    github_owner: str | None = Field(default=None, description="GitHub repository owner")
    github_repo: str | None = Field(default=None, description="GitHub repository name")
    pr_number: int | None = Field(default=None, description="Pull request number")


class FindingResponse(BaseModel):
    """A single security finding."""

    id: str
    title: str
    severity: str
    description: str
    evidence: str = ""
    remediation: str = ""
    cwe_id: str | None = None
    location: str | None = None

    # For PR inline comments
    file_path: str | None = None
    line_start: int | None = None
    line_end: int | None = None


class AttackRunResponse(BaseModel):
    """Response containing attack run details."""

    id: str
    organization_id: str
    workspace_id: str
    repo_url: str
    commit_sha: str
    status: str
    stage: str
    findings: list[FindingResponse]
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None

    # PR context
    trigger_type: str = "manual"
    github_owner: str | None = None
    github_repo: str | None = None
    pr_number: int | None = None


class AttackRunListResponse(BaseModel):
    """Paginated list of attack runs."""

    attack_runs: list[AttackRunResponse]
    total: int
    page: int
    page_size: int
