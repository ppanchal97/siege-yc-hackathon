class AttackRunError(Exception):
    """Base exception for all attack_run errors."""

    pass


class ScanCancelledException(AttackRunError):
    """Raised when a scan is cancelled due to a newer scan.

    This is not an error condition - it means a newer scan
    superseded this one (e.g., new commits pushed to PR).
    """

    pass


class SetupError(AttackRunError):
    """Error during target setup in sandbox."""

    pass


class CloneError(SetupError):
    """Failed to clone repository into sandbox.

    Attributes:
        repo_url: The repository URL that failed to clone.
        message: Detailed error message.
    """

    def __init__(self, repo_url: str, message: str) -> None:
        self.repo_url = repo_url
        self.message = message
        super().__init__(f"Failed to clone {repo_url}: {message}")


class AgentError(AttackRunError):
    """Error during agent interaction."""

    pass


class AgentStartError(AgentError):
    """Agent failed to start or become healthy."""

    pass


class AgentConnectionError(AgentError):
    """Failed to establish connection to agent."""

    pass


class AgentTimeoutError(AgentError):
    """Agent operation timed out."""

    pass


class AgentProtocolError(AgentError):
    """Invalid or unexpected message from agent."""

    pass


class DependencyInstallError(SetupError):
    """Failed to install dependencies in sandbox.

    Attributes:
        service_name: Name of the service that failed.
        command: The install command that failed.
        stderr: Error output from the command.
    """

    def __init__(self, service_name: str, command: str, stderr: str) -> None:
        self.service_name = service_name
        self.command = command
        self.stderr = stderr
        super().__init__(
            f"Failed to install dependencies for '{service_name}': {stderr[:500]}"
        )


class BuildError(SetupError):
    """Failed to build application in sandbox.

    Attributes:
        service_name: Name of the service that failed.
        command: The build command that failed.
        stderr: Error output from the command.
    """

    def __init__(self, service_name: str, command: str, stderr: str) -> None:
        self.service_name = service_name
        self.command = command
        self.stderr = stderr
        super().__init__(f"Failed to build '{service_name}': {stderr[:500]}")


class AppStartError(SetupError):
    """Failed to start application in sandbox.

    Attributes:
        service_name: Name of the service that failed.
        command: The start command that failed.
        message: Error message.
    """

    def __init__(self, service_name: str, command: str | None, message: str) -> None:
        self.service_name = service_name
        self.command = command
        self.message = message
        super().__init__(f"Failed to start '{service_name}': {message}")


class HealthCheckError(SetupError):
    """Application failed health check.

    Attributes:
        service_name: Name of the service that failed.
        url: The health check URL that failed.
        timeout: How long we waited before giving up.
        last_error: The last error message received.
        app_log: Last lines of the application log (for debugging).
    """

    def __init__(
        self,
        service_name: str,
        url: str,
        timeout: int,
        last_error: str,
        app_log: str | None = None,
    ) -> None:
        self.service_name = service_name
        self.url = url
        self.timeout = timeout
        self.last_error = last_error
        self.app_log = app_log
        msg = f"'{service_name}' not healthy after {timeout}s at {url}: {last_error}"
        if app_log:
            msg += f"\nApp log:\n{app_log}"
        super().__init__(msg)

