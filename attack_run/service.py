import logging
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from .agent import health_check, run_unified_attack
from .attack_run import AttackRun, AttackRunStatus, Stage
from .setup import TargetInfo, clone_repos, install_and_build_services, start_services

if TYPE_CHECKING:
    from app.sandbox import Pool, Sandbox
    from app.workspace import AppConfig

logger = logging.getLogger(__name__)


class AttackRunService:
    """Orchestrates attack runs against target repositories.

    Manages the full lifecycle of attack runs including:
    - Sandbox acquisition and release
    - Multi-service setup (clone, install, build, start)
    - Agent health checking
    - Attack execution
    - Finding collection

    Thread Safety:
        Safe to use from multiple async tasks. Each attack run
        uses its own sandbox and state.

    Usage:
        service = AttackRunService(pool)
        result = await service.start(
            repo_url="https://github.com/org/repo",
            commit_sha="abc123",
            config=app_config,
        )
        print(f"Found {len(result.findings)} vulnerabilities")
    """

    def __init__(self, pool: "Pool") -> None:
        """Initialize the attack run service.

        Args:
            pool: Sandbox pool for acquiring/releasing sandboxes.
        """
        self._pool = pool

    async def start(
        self,
        repo_url: str,
        commit_sha: str,
        config: "AppConfig",
        attack_timeout: int = 600,
    ) -> AttackRun:
        """Start an attack run against a repository.

        Uses the unified approach:
        1. Create AttackRun entity (PENDING)
        2. Acquire sandbox (ACQUIRING_SANDBOX)
        3. Clone all repositories (CLONING)
        4. Try to start application (SETTING_UP)
        5. Health check attack agent
        6. Run unified attack (ATTACKING) - probe app + trace to source
        7. Release sandbox (RELEASING_SANDBOX)
        8. Mark complete (COMPLETE)

        On any error, status is set to FAILED and the sandbox is released.

        Args:
            repo_url: Git repository URL that triggered the attack (from PR).
            commit_sha: Specific commit SHA to analyze.
            config: Application configuration with services list.
            attack_timeout: Maximum time for the attack phase in seconds.

        Returns:
            AttackRun with results (or error info if failed).
        """
        # Create attack run entity
        attack_run = AttackRun(
            id=str(uuid.uuid4()),
            organization_id=config.organization_id,
            workspace_id=config.id,
            repo_url=repo_url,
            commit_sha=commit_sha,
            created_at=datetime.now(timezone.utc),
        )

        logger.info(
            "Starting attack run %s against %s at %s (%d service(s))",
            attack_run.id,
            repo_url,
            commit_sha[:8],
            len(config.services),
        )

        sandbox: "Sandbox | None" = None

        try:
            # Update status to running
            attack_run.status = AttackRunStatus.RUNNING
            attack_run.started_at = datetime.now(timezone.utc)

            # Acquire sandbox
            attack_run.stage = Stage.ACQUIRING_SANDBOX
            logger.info("Acquiring sandbox for attack run %s", attack_run.id)
            sandbox = await self._pool.acquire()
            attack_run.sandbox_id = sandbox.id
            logger.info(
                "Acquired sandbox %s for attack run %s",
                sandbox.id,
                attack_run.id,
            )

            # Clone repositories
            attack_run.stage = Stage.CLONING
            logger.info(
                "Cloning %d repository(s) for attack run %s",
                len(config.services),
                attack_run.id,
            )
            target_paths = await clone_repos(
                sandbox,
                config,
                triggered_repo_url=repo_url,
                triggered_commit_sha=commit_sha,
            )

            # Try to start application (for dynamic probing)
            attack_run.stage = Stage.SETTING_UP
            targets: list[TargetInfo] = []
            app_failed_to_start = False

            try:
                logger.info(
                    "Installing and starting %d service(s) for attack run %s",
                    len(config.services),
                    attack_run.id,
                )
                await install_and_build_services(sandbox, config)
                targets = await start_services(sandbox, config)
                if targets:
                    attack_run.target_url = targets[0].url
            except Exception as e:
                logger.warning(
                    "Application failed to start for attack run %s, falling back to static-only: %s",
                    attack_run.id,
                    e,
                )
                app_failed_to_start = True
                attack_run.app_failed_to_start = True

            # Health check attack agent (always with browser enabled for unified approach)
            logger.info("Health checking agent for attack run %s", attack_run.id)
            await health_check(sandbox, enable_browser=True)

            # Run unified attack
            attack_run.stage = Stage.ATTACKING
            logger.info(
                "Running unified attack for attack run %s",
                attack_run.id,
            )
            findings = await run_unified_attack(
                sandbox=sandbox,
                targets=targets,
                target_paths=target_paths,
                instructions=config.instructions,
                timeout=attack_timeout,
                static_only=app_failed_to_start,
            )

            attack_run.findings = findings

            # Release sandbox
            attack_run.stage = Stage.RELEASING_SANDBOX
            logger.info(
                "Releasing sandbox %s for attack run %s",
                sandbox.id,
                attack_run.id,
            )
            await self._pool.release(sandbox)
            sandbox = None  # Mark as released

            # Complete
            attack_run.stage = Stage.COMPLETE
            attack_run.status = AttackRunStatus.COMPLETE
            attack_run.completed_at = datetime.now(timezone.utc)

            logger.info(
                "Attack run %s complete. Found %d findings "
                "(critical=%d, high=%d, medium=%d, low=%d, info=%d)",
                attack_run.id,
                len(findings),
                attack_run.critical_count,
                attack_run.high_count,
                len(attack_run.findings_by_severity["medium"]),
                len(attack_run.findings_by_severity["low"]),
                len(attack_run.findings_by_severity["info"]),
            )

        except Exception as e:
            logger.error(
                "Attack run %s failed: %s",
                attack_run.id,
                e,
                exc_info=True,
            )
            attack_run.status = AttackRunStatus.FAILED
            attack_run.stage = Stage.FAILED
            attack_run.error_message = str(e)
            attack_run.completed_at = datetime.now(timezone.utc)

        finally:
            # Always release sandbox if still held
            if sandbox is not None:
                try:
                    logger.info(
                        "Releasing sandbox %s after failure in attack run %s",
                        sandbox.id,
                        attack_run.id,
                    )
                    await self._pool.release(sandbox)
                except Exception as release_error:
                    logger.error(
                        "Failed to release sandbox %s: %s",
                        sandbox.id,
                        release_error,
                    )

        return attack_run
