import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class ActiveScan:
    """Represents an in-progress scan."""

    attack_run_id: str
    check_run_id: Optional[int]
    started_at: datetime
    task: Optional[asyncio.Task] = None
    cancelled: bool = False


# In-memory registry of active scans
# Key: scan_key (e.g., "owner/repo#42" for PR, "workspace:branch" for baseline)
_active_scans: dict[str, ActiveScan] = {}

# Set of cancelled attack run IDs for quick lookup
_cancelled_ids: set[str] = set()


def _pr_scan_key(github_owner: str, github_repo: str, pr_number: int) -> str:
    """Generate scan key for PR scans."""
    return f"{github_owner}/{github_repo}#{pr_number}"


def _baseline_scan_key(workspace_id: str, branch: str) -> str:
    """Generate scan key for baseline scans."""
    return f"{workspace_id}:{branch}"


def register_pr_scan(
    github_owner: str,
    github_repo: str,
    pr_number: int,
    attack_run_id: str,
    check_run_id: Optional[int] = None,
    task: Optional[asyncio.Task] = None,
) -> Optional[ActiveScan]:
    """Register a new PR scan, returning any existing scan to cancel.

    Args:
        github_owner: GitHub repository owner.
        github_repo: GitHub repository name.
        pr_number: Pull request number.
        attack_run_id: ID of the new attack run.
        check_run_id: Optional GitHub check run ID.
        task: Optional asyncio task for the scan.

    Returns:
        The previous ActiveScan if one was in progress (needs cancellation),
        or None if this is the first scan for this target.
    """
    key = _pr_scan_key(github_owner, github_repo, pr_number)

    # Check for existing scan
    existing = _active_scans.get(key)

    # Register new scan
    _active_scans[key] = ActiveScan(
        attack_run_id=attack_run_id,
        check_run_id=check_run_id,
        started_at=datetime.now(timezone.utc),
        task=task,
    )

    if existing:
        logger.info(
            "Replacing scan %s with %s for %s",
            existing.attack_run_id,
            attack_run_id,
            key,
        )
        # Mark old scan as cancelled
        existing.cancelled = True
        _cancelled_ids.add(existing.attack_run_id)

    return existing


def register_baseline_scan(
    workspace_id: str,
    branch: str,
    attack_run_id: str,
    task: Optional[asyncio.Task] = None,
) -> Optional[ActiveScan]:
    """Register a new baseline scan, returning any existing scan to cancel.

    Args:
        workspace_id: Workspace ID.
        branch: Branch being scanned.
        attack_run_id: ID of the new attack run.
        task: Optional asyncio task for the scan.

    Returns:
        The previous ActiveScan if one was in progress (needs cancellation),
        or None if this is the first scan for this target.
    """
    key = _baseline_scan_key(workspace_id, branch)

    # Check for existing scan
    existing = _active_scans.get(key)

    # Register new scan
    _active_scans[key] = ActiveScan(
        attack_run_id=attack_run_id,
        check_run_id=None,  # Baseline scans don't have check runs
        started_at=datetime.now(timezone.utc),
        task=task,
    )

    if existing:
        logger.info(
            "Replacing baseline scan %s with %s for %s",
            existing.attack_run_id,
            attack_run_id,
            key,
        )
        # Mark old scan as cancelled
        existing.cancelled = True
        _cancelled_ids.add(existing.attack_run_id)

    return existing


def unregister_pr_scan(
    github_owner: str,
    github_repo: str,
    pr_number: int,
    attack_run_id: str,
) -> None:
    """Unregister a completed PR scan.

    Only removes if the registered scan matches the given attack_run_id,
    to avoid removing a newer scan that replaced this one.

    Args:
        github_owner: GitHub repository owner.
        github_repo: GitHub repository name.
        pr_number: Pull request number.
        attack_run_id: ID of the attack run to unregister.
    """
    key = _pr_scan_key(github_owner, github_repo, pr_number)
    current = _active_scans.get(key)

    if current and current.attack_run_id == attack_run_id:
        del _active_scans[key]
        logger.debug("Unregistered PR scan %s for %s", attack_run_id, key)

    # Clean up cancelled ID
    _cancelled_ids.discard(attack_run_id)


def unregister_baseline_scan(
    workspace_id: str,
    branch: str,
    attack_run_id: str,
) -> None:
    """Unregister a completed baseline scan.

    Args:
        workspace_id: Workspace ID.
        branch: Branch that was scanned.
        attack_run_id: ID of the attack run to unregister.
    """
    key = _baseline_scan_key(workspace_id, branch)
    current = _active_scans.get(key)

    if current and current.attack_run_id == attack_run_id:
        del _active_scans[key]
        logger.debug("Unregistered baseline scan %s for %s", attack_run_id, key)

    # Clean up cancelled ID
    _cancelled_ids.discard(attack_run_id)


def is_cancelled(attack_run_id: str) -> bool:
    """Check if an attack run has been cancelled.

    Args:
        attack_run_id: ID of the attack run.

    Returns:
        True if the attack run has been cancelled.
    """
    return attack_run_id in _cancelled_ids


def get_active_scan_for_pr(
    github_owner: str,
    github_repo: str,
    pr_number: int,
) -> Optional[ActiveScan]:
    """Get the active scan for a PR, if any.

    Args:
        github_owner: GitHub repository owner.
        github_repo: GitHub repository name.
        pr_number: Pull request number.

    Returns:
        ActiveScan if one exists, None otherwise.
    """
    key = _pr_scan_key(github_owner, github_repo, pr_number)
    return _active_scans.get(key)


def get_active_scan_for_baseline(
    workspace_id: str,
    branch: str,
) -> Optional[ActiveScan]:
    """Get the active baseline scan, if any.

    Args:
        workspace_id: Workspace ID.
        branch: Branch name.

    Returns:
        ActiveScan if one exists, None otherwise.
    """
    key = _baseline_scan_key(workspace_id, branch)
    return _active_scans.get(key)


def clear_all() -> None:
    """Clear all active scans. For testing purposes."""
    _active_scans.clear()
    _cancelled_ids.clear()
