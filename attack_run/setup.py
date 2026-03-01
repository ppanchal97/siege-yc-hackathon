import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .exceptions import (
    AppStartError,
    BuildError,
    CloneError,
    DependencyInstallError,
    HealthCheckError,
)

# Import at runtime - needed for exception handling in start_app
from app.sandbox.exceptions import SandboxExecutionError

if TYPE_CHECKING:
    from app.sandbox import Sandbox
    from app.workspace import AppConfig, ServiceConfig

logger = logging.getLogger(__name__)

# Default target directory (used for single-service backwards compatibility)
DEFAULT_TARGET_DIR = "/home/sandbox/target"

# Timeouts for setup operations
CLONE_TIMEOUT = 300.0  # 5 minutes for large repos
INSTALL_TIMEOUT = 600.0  # 10 minutes for dependency installation
BUILD_TIMEOUT = 600.0  # 10 minutes for builds
START_TIMEOUT = 10.0  # Background command (sprites SDK returns quickly)
HEALTH_POLL_INTERVAL = 2  # Seconds between health check attempts


@dataclass
class TargetInfo:
    """Information about a running service target.

    Returned by start_services for each service with an HTTP endpoint.

    Attributes:
        name: Service name (matches ServiceConfig.name).
        url: Full URL to the running service (e.g., http://localhost:3000).
        port: Port the service is listening on.
    """

    name: str
    url: str
    port: int


async def clone_repo(
    sandbox: "Sandbox",
    repo_url: str,
    ref: str,
    target_dir: str = DEFAULT_TARGET_DIR,
) -> None:
    """Clone a repository into the sandbox.

    Clones the specified repository and checks out the specified ref
    (branch name or commit SHA).

    Args:
        sandbox: The sandbox to clone into.
        repo_url: Git repository URL (HTTPS or SSH).
        ref: Branch name or commit SHA to checkout.
        target_dir: Directory to clone into.

    Raises:
        CloneError: If clone or checkout fails.
    """
    logger.info(
        "Cloning %s at %s into %s (sandbox: %s)",
        repo_url,
        ref[:12] if len(ref) > 12 else ref,
        target_dir,
        sandbox.id,
    )

    # Clone the repository
    clone_result = await sandbox.execute(
        f"git clone {repo_url} {target_dir}",
        timeout=CLONE_TIMEOUT,
    )

    logger.info(
        "Git clone result: exit=%d, stdout=%s, stderr=%s",
        clone_result.exit_code,
        clone_result.stdout[:500] if clone_result.stdout else "(none)",
        clone_result.stderr[:500] if clone_result.stderr else "(none)",
    )

    if clone_result.exit_code != 0:
        logger.error(
            "Git clone failed (exit %d): %s",
            clone_result.exit_code,
            clone_result.stderr,
        )
        raise CloneError(repo_url, f"Git clone failed: {clone_result.stderr}")

    # Checkout specific ref (branch or SHA)
    checkout_result = await sandbox.execute(
        f"cd {target_dir} && git checkout {ref}",
        timeout=60.0,
    )

    if checkout_result.exit_code != 0:
        logger.error(
            "Git checkout failed (exit %d): %s",
            checkout_result.exit_code,
            checkout_result.stderr,
        )
        raise CloneError(
            repo_url,
            f"Failed to checkout {ref}: {checkout_result.stderr}",
        )

    # Validate clone succeeded
    validate_result = await sandbox.execute(f"ls -la {target_dir}")
    if not validate_result.stdout or "total" not in validate_result.stdout:
        logger.error(
            "Clone validation failed: exit=%d, stdout=%s, stderr=%s",
            validate_result.exit_code,
            validate_result.stdout[:200] if validate_result.stdout else "(none)",
            validate_result.stderr[:200] if validate_result.stderr else "(none)",
        )
        raise CloneError(repo_url, "Clone validation failed: directory not accessible")

    logger.info("Successfully cloned %s at %s", repo_url, ref[:12])


async def setup_environment(
    sandbox: "Sandbox",
    service: "ServiceConfig",
    shared_env_vars: dict[str, str],
    shared_secrets: dict[str, str],
) -> None:
    """Write environment variables to .env file for a service.

    Merges shared and service-specific variables, with service-specific
    values taking precedence.

    Args:
        sandbox: The sandbox to write to.
        service: Service configuration.
        shared_env_vars: Environment variables shared by all services.
        shared_secrets: Secrets shared by all services.
    """
    # Merge: shared + service-specific (service overrides shared)
    env_vars = {**shared_env_vars, **service.env_vars}
    secrets = {**shared_secrets, **service.secrets}
    all_vars = {**env_vars, **secrets}

    if not all_vars:
        logger.debug("No environment variables for service %s", service.name)
        return

    # Format as KEY="escaped_value"
    lines = []
    for key, value in all_vars.items():
        # Escape backslashes and double quotes
        escaped_value = value.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'{key}="{escaped_value}"')

    env_content = "\n".join(lines) + "\n"
    env_path = f"{service.target_dir}/.env"

    await sandbox.write_file(env_path, env_content)
    logger.info(
        "Wrote %d environment variables to %s for service %s",
        len(all_vars),
        env_path,
        service.name,
    )


async def install_dependencies(
    sandbox: "Sandbox",
    service: "ServiceConfig",
) -> None:
    """Run install command for a service.

    Args:
        sandbox: The sandbox to run in.
        service: Service configuration with install_command.

    Raises:
        DependencyInstallError: If install command fails.
    """
    if not service.install_command:
        logger.debug("No install command for service %s", service.name)
        return

    logger.info(
        "Installing dependencies for %s: %s",
        service.name,
        service.install_command,
    )

    result = await sandbox.execute(
        f"cd {service.target_dir} && {service.install_command}",
        timeout=INSTALL_TIMEOUT,
    )

    if result.exit_code != 0:
        logger.error(
            "Install failed for %s (exit %d): %s",
            service.name,
            result.exit_code,
            result.stderr,
        )
        raise DependencyInstallError(
            service.name,
            service.install_command,
            result.stderr or result.stdout or "Unknown error",
        )

    logger.info("Dependencies installed for %s", service.name)


async def build_app(
    sandbox: "Sandbox",
    service: "ServiceConfig",
) -> None:
    """Run build command for a service.

    Args:
        sandbox: The sandbox to run in.
        service: Service configuration with build_command.

    Raises:
        BuildError: If build command fails.
    """
    if not service.build_command:
        logger.debug("No build command for service %s", service.name)
        return

    logger.info("Building %s: %s", service.name, service.build_command)

    result = await sandbox.execute(
        f"cd {service.target_dir} && {service.build_command}",
        timeout=BUILD_TIMEOUT,
    )

    if result.exit_code != 0:
        logger.error(
            "Build failed for %s (exit %d): %s",
            service.name,
            result.exit_code,
            result.stderr,
        )
        raise BuildError(
            service.name,
            service.build_command,
            result.stderr or result.stdout or "Unknown error",
        )

    logger.info("Build complete for %s", service.name)


async def start_app(
    sandbox: "Sandbox",
    service: "ServiceConfig",
) -> None:
    """Start application in background with environment loaded.

    Sources .env file and runs the start command in background.
    Uses nohup to prevent hangup signals and redirects output to app.log.

    Args:
        sandbox: The sandbox to run in.
        service: Service configuration with start_command.

    Raises:
        AppStartError: If start command is missing or fails.
    """
    if not service.start_command:
        if service.port is not None:
            raise AppStartError(
                service.name,
                None,
                f"Service has port {service.port} but no start_command",
            )
        logger.debug("No start command for service %s (no port)", service.name)
        return

    # Resolve common command aliases (sandbox has python3, not python)
    start_cmd = service.start_command
    if start_cmd.startswith("python "):
        start_cmd = "python3" + start_cmd[6:]

    logger.info("Starting %s: %s", service.name, start_cmd)

    # Build command that sources .env and runs in background
    # - set -a: auto-export all variables
    # - source .env: load environment (ignore error if no .env)
    # - set +a: stop auto-export
    # - nohup: prevent hangup signal
    # - </dev/null: close stdin (required for sprites SDK)
    # - > app.log 2>&1 &: redirect all output to log and background
    cmd = (
        f"cd {service.target_dir} && "
        f"set -a && source .env 2>/dev/null; set +a && "
        f"nohup {start_cmd} </dev/null > app.log 2>&1 &"
    )

    try:
        await sandbox.execute(cmd, timeout=START_TIMEOUT)
    except SandboxExecutionError as e:
        # Sprites SDK may report timeout for background commands (SDK bug)
        # This is expected - the health check will verify the app started
        if "timed out" in str(e).lower():
            logger.warning(
                "Start command timeout for %s (expected for background): %s",
                service.name,
                e,
            )
        else:
            raise AppStartError(service.name, start_cmd, str(e))

    # Give it a moment to start
    await asyncio.sleep(2)
    logger.info("Started %s (pending health check)", service.name)


async def wait_for_healthy(
    sandbox: "Sandbox",
    services: list["ServiceConfig"],
    timeout: int = 60,
) -> list[TargetInfo]:
    """Wait for all services with ports to become healthy.

    Polls each service's health endpoint until it responds or times out.

    Args:
        sandbox: The sandbox with running services.
        services: List of service configurations.
        timeout: Maximum time to wait for all services (seconds).

    Returns:
        List of TargetInfo for services with HTTP endpoints.

    Raises:
        HealthCheckError: If any service fails to become healthy.
    """
    targets: list[TargetInfo] = []
    start_time = asyncio.get_running_loop().time()

    for service in services:
        if service.port is None:
            logger.debug("Skipping health check for %s (no port)", service.name)
            continue

        # Calculate remaining time for this service
        elapsed = asyncio.get_running_loop().time() - start_time
        remaining = timeout - elapsed
        if remaining <= 0:
            raise HealthCheckError(
                service.name,
                f"http://localhost:{service.port}{service.health_check_path}",
                timeout,
                "Timeout exhausted by previous services",
            )

        # Poll until healthy or timeout
        health_url = f"http://localhost:{service.port}{service.health_check_path}"
        service_start = asyncio.get_running_loop().time()
        last_error = ""

        logger.info("Waiting for %s at %s", service.name, health_url)

        while asyncio.get_running_loop().time() - service_start < remaining:
            try:
                result = await sandbox.execute(
                    f"curl -sf {health_url}",
                    timeout=10.0,  # Increased timeout for slow responses
                )
            except SandboxExecutionError as e:
                # Command timed out - treat as failed attempt
                last_error = str(e)
                await asyncio.sleep(HEALTH_POLL_INTERVAL)
                continue

            if result.exit_code == 0:
                logger.info("Service %s is healthy at %s", service.name, health_url)
                targets.append(
                    TargetInfo(
                        name=service.name,
                        url=f"http://localhost:{service.port}",
                        port=service.port,
                    )
                )
                break

            last_error = result.stderr or result.stdout or "No response"
            await asyncio.sleep(HEALTH_POLL_INTERVAL)
        else:
            # Timeout reached - try to get app log for debugging
            app_log = None
            try:
                log_result = await sandbox.execute(
                    f"tail -50 {service.target_dir}/app.log 2>/dev/null || echo 'No log'",
                    timeout=5.0,
                )
                app_log = log_result.stdout
            except Exception:
                pass

            raise HealthCheckError(
                service.name,
                health_url,
                int(remaining),
                last_error,
                app_log,
            )

    return targets


async def install_and_build_services(
    sandbox: "Sandbox",
    config: "AppConfig",
) -> None:
    """Install dependencies and build all services.

    Assumes repositories are already cloned by clone_repos().

    For each service:
    1. Setup environment variables (.env file)
    2. Install dependencies (npm install, pip install, etc.)
    3. Build application (npm run build, etc.)

    Args:
        sandbox: The sandbox with cloned repositories.
        config: Application configuration with services list.

    Raises:
        DependencyInstallError: If install command fails.
        BuildError: If build command fails.
    """
    logger.info("Installing and building %d service(s)", len(config.services))

    for service in config.services:
        # Setup environment (skip if using existing env)
        if service.use_existing_env:
            logger.info("Service %s: using existing .env file", service.name)
        else:
            await setup_environment(
                sandbox,
                service,
                config.shared_env_vars,
                config.shared_secrets,
            )

        # Install dependencies
        await install_dependencies(sandbox, service)

        # Build
        await build_app(sandbox, service)

    logger.info("All services installed and built")


async def start_services(
    sandbox: "Sandbox",
    config: "AppConfig",
) -> list[TargetInfo]:
    """Start all services and wait for them to become healthy.

    Assumes repositories are cloned and dependencies installed.

    Args:
        sandbox: The sandbox with built applications.
        config: Application configuration with services list.

    Returns:
        List of TargetInfo for services with HTTP endpoints.

    Raises:
        AppStartError: If start command fails.
        HealthCheckError: If service doesn't become healthy.
    """
    logger.info("Starting %d service(s)", len(config.services))

    for service in config.services:
        await start_app(sandbox, service)

    return await wait_for_healthy(
        sandbox,
        config.services,
        config.health_check_timeout,
    )


async def clone_repos(
    sandbox: "Sandbox",
    config: "AppConfig",
    triggered_repo_url: str,
    triggered_commit_sha: str,
) -> list[str]:
    """Clone all repositories into sandbox.

    This is the ONLY function that clones. Called once at start of attack.

    Args:
        sandbox: The sandbox to clone into.
        config: Application configuration with services list.
        triggered_repo_url: Repository URL that triggered the attack.
        triggered_commit_sha: Commit SHA for the triggered repo.

    Returns:
        List of target directories where code was cloned.

    Raises:
        CloneError: If cloning fails.
    """
    logger.info(
        "Cloning %d repository(s) (triggered: %s)",
        len(config.services),
        triggered_repo_url,
    )

    paths: list[str] = []

    for service in config.services:
        # Handle local path vs git clone
        if service.local_path:
            # Files are mounted via Docker volume - just verify they exist
            logger.info(
                "Service %s: using local path %s (mounted at %s)",
                service.name,
                service.local_path,
                service.target_dir,
            )
            result = await sandbox.execute(f"ls -la {service.target_dir}")
            if result.exit_code != 0:
                raise CloneError(
                    service.local_path,
                    f"Local path not accessible at {service.target_dir}: {result.stderr}",
                )
        else:
            # Determine which ref to use
            if service.repo_url == triggered_repo_url:
                ref = triggered_commit_sha
            else:
                ref = service.default_ref

            await clone_repo(sandbox, service.repo_url, ref, service.target_dir)

        paths.append(service.target_dir)

    return paths
