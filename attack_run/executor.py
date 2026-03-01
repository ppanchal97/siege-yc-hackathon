import logging
import os
import uuid
from datetime import datetime, timezone

from app.db import get_db
from app.sandbox import DockerProvider, Sandbox
from app.workspace import AppConfig

from .agent import health_check, run_unified_attack
from .attack_run import AttackRun, AttackRunStatus, Stage, TriggerType
from .cancellation import is_cancelled
from .exceptions import ScanCancelledException
from .repository import AttackRunRepository
from .setup import TargetInfo, clone_repos, install_and_build_services, start_services

logger = logging.getLogger(__name__)


def _check_cancelled(attack_run_id: str) -> None:
    """Check if scan is cancelled and raise if so."""
    if is_cancelled(attack_run_id):
        logger.info("Scan %s cancelled, stopping execution", attack_run_id)
        raise ScanCancelledException(f"Scan {attack_run_id} cancelled")


# OAuth token environment variable name
OAUTH_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"

# Agent paths (must match sandbox image layout)
AGENT_DIR = "/home/sandbox/attack_agent"
SECRETS_PATH = "/home/sandbox/.secrets"
TOKEN_FILE = f"{SECRETS_PATH}/agent_token"


async def setup_credentials(sandbox: Sandbox, oauth_token: str) -> str:
    """Set up agent credentials in sandbox.

    Args:
        sandbox: The sandbox to set up credentials in.
        oauth_token: OAuth token for Claude API.

    Returns:
        The generated agent token.
    """
    logger.info("Setting up credentials in sandbox %s", sandbox.id)

    agent_token = f"agent-{uuid.uuid4().hex[:16]}"

    await sandbox.execute(f"mkdir -p {SECRETS_PATH}")
    await sandbox.write_file(TOKEN_FILE, agent_token)

    attack_agent_env = f"""# Attack agent configuration
CLAUDE_CODE_OAUTH_TOKEN={oauth_token}
AGENT_EXECUTOR_TOKEN={agent_token}
SECRETS_FILE_PATH={TOKEN_FILE}
ENVIRONMENT=development
WORKSPACE_DIR=/home/sandbox/target
"""
    await sandbox.write_file(f"{AGENT_DIR}/.env", attack_agent_env)

    logger.info("Credentials configured in sandbox %s", sandbox.id)
    return agent_token


async def execute_attack_run(
    attack_run_id: str,
    workspace: AppConfig,
    repo_url: str,
    commit_sha: str,
    repo: AttackRunRepository,
    changed_files: list[str] | None = None,
) -> None:
    """Execute an attack run in the background.

    Uses the unified approach:
    1. Clone repositories
    2. Try to start the application
    3. Run unified attack (probe app + trace to source)
    4. Fall back to static-only if app fails to start

    Args:
        attack_run_id: ID of the attack run to execute.
        workspace: Workspace configuration with services.
        repo_url: Repository URL that triggered the attack.
        commit_sha: Commit SHA to analyze.
        repo: Repository for persisting attack run state.
        changed_files: List of files changed in PR (for focus).
    """
    attack_run = await repo.get(attack_run_id)
    if attack_run is None:
        logger.error("Attack run %s not found", attack_run_id)
        return

    provider = DockerProvider()
    sandbox: Sandbox | None = None

    try:
        _check_cancelled(attack_run_id)

        # Mark as running
        attack_run.status = AttackRunStatus.RUNNING
        attack_run.started_at = datetime.now(timezone.utc)
        attack_run.stage = Stage.ACQUIRING_SANDBOX
        await repo.update(attack_run)

        # Get OAuth token
        oauth_token = os.environ.get(OAUTH_TOKEN_ENV)
        if not oauth_token:
            raise RuntimeError(f"{OAUTH_TOKEN_ENV} environment variable not set")

        _check_cancelled(attack_run_id)

        # Create sandbox
        logger.info("Creating sandbox for attack run %s", attack_run_id)
        sandbox = await provider.create()
        attack_run.sandbox_id = sandbox.id
        await repo.update(attack_run)

        logger.info("Sandbox %s created for attack run %s", sandbox.id, attack_run_id)

        _check_cancelled(attack_run_id)

        # Setup credentials
        await setup_credentials(sandbox, oauth_token)

        _check_cancelled(attack_run_id)

        # Execute unified attack
        findings = await _execute_unified_attack(
            attack_run, workspace, repo_url, commit_sha, sandbox, repo,
            changed_files=changed_files,
        )

        _check_cancelled(attack_run_id)

        # Parse location into file_path/line_start/line_end for PR comments
        parsed_findings = [f.with_parsed_location() for f in findings]

        # Mark as complete
        attack_run.findings = parsed_findings
        attack_run.status = AttackRunStatus.COMPLETE
        attack_run.stage = Stage.COMPLETE
        attack_run.completed_at = datetime.now(timezone.utc)
        await repo.update(attack_run)

        logger.info(
            "Attack run %s complete with %d findings",
            attack_run_id,
            len(findings),
        )

    except ScanCancelledException:
        attack_run.status = AttackRunStatus.CANCELLED
        attack_run.stage = Stage.CANCELLED
        attack_run.error_message = "Cancelled: newer scan triggered"
        attack_run.completed_at = datetime.now(timezone.utc)
        await repo.update(attack_run)
        logger.info("Attack run %s cancelled", attack_run_id)

    except Exception as e:
        logger.exception("Attack run %s failed: %s", attack_run_id, e)
        attack_run.status = AttackRunStatus.FAILED
        attack_run.stage = Stage.FAILED
        attack_run.error_message = str(e)
        attack_run.completed_at = datetime.now(timezone.utc)
        await repo.update(attack_run)

    finally:
        if sandbox is not None:
            try:
                attack_run.stage = Stage.RELEASING_SANDBOX
                await repo.update(attack_run)
                logger.info("Destroying sandbox %s", sandbox.id)
                await provider.destroy(sandbox.id)
            except Exception as e:
                logger.error("Failed to destroy sandbox %s: %s", sandbox.id, e)


async def _execute_unified_attack(
    attack_run: AttackRun,
    workspace: AppConfig,
    repo_url: str,
    commit_sha: str,
    sandbox: Sandbox,
    repo: AttackRunRepository,
    changed_files: list[str] | None = None,
):
    """Execute unified attack: probe app + trace to source.

    1. Clone repositories
    2. Try to start application
    3. If app starts: probe dynamically + trace to source
    4. If app fails: fall back to static-only analysis
    """
    # Store analyzed files for PR report
    if changed_files:
        attack_run.analyzed_files = changed_files
        await repo.update(attack_run)

    # Clone repositories (always needed for source tracing)
    attack_run.stage = Stage.CLONING
    await repo.update(attack_run)

    target_paths = await clone_repos(sandbox, workspace, repo_url, commit_sha)

    # Try to start application (for dynamic probing)
    attack_run.stage = Stage.SETTING_UP
    await repo.update(attack_run)

    targets: list[TargetInfo] = []
    app_failed_to_start = False

    try:
        await install_and_build_services(sandbox, workspace)
        targets = await start_services(sandbox, workspace)
        if targets:
            attack_run.target_url = targets[0].url
            logger.info("Application started at %s", targets[0].url)
    except Exception as e:
        logger.warning("Application failed to start, falling back to static-only: %s", e)
        app_failed_to_start = True
        attack_run.app_failed_to_start = True
        await repo.update(attack_run)

    # Start agent and run unified attack
    attack_run.stage = Stage.ATTACKING
    await repo.update(attack_run)

    # Health check with browser enabled (always, for unified approach)
    await health_check(sandbox, enable_browser=True)

    # Run unified attack
    findings = await run_unified_attack(
        sandbox=sandbox,
        targets=targets,
        target_paths=target_paths,
        instructions=workspace.instructions,
        changed_files=changed_files,
        static_only=app_failed_to_start,
    )

    # Compute fingerprints for baseline comparison
    for finding in findings:
        finding.compute_fingerprint()

    # Compare against baseline for PR scans
    if attack_run.trigger_type == TriggerType.PR:
        # Lazy import to avoid circular dependency
        from app.baseline.repository import BaselineRepository
        from app.baseline.service import BaselineService

        db = get_db()
        baseline_repo = BaselineRepository(db)
        baseline_service = BaselineService(baseline_repo)

        comparison = await baseline_service.compare_to_baseline(
            workspace_id=attack_run.workspace_id,
            organization_id=attack_run.organization_id,
            findings=findings,
            branch="main",
        )

        # Store comparison results
        attack_run.existing_findings_count = comparison.existing_count
        attack_run.fixed_findings_count = comparison.fixed_count
        attack_run.has_baseline = comparison.has_baseline
        attack_run.fixed_findings_details = [
            {"title": f.title, "severity": f.severity, "path": f.path}
            for f in comparison.fixed_findings
        ]
        await repo.update(attack_run)

        # Return only new findings for PR comment
        return comparison.new_findings

    return findings
