from .attack_run import AttackRun, AttackRunStatus, Stage, TriggerType
from .cancellation import (
    is_cancelled,
    register_baseline_scan,
    register_pr_scan,
    unregister_baseline_scan,
    unregister_pr_scan,
)
from .exceptions import (
    AgentConnectionError,
    AgentError,
    AgentProtocolError,
    AgentStartError,
    AgentTimeoutError,
    AppStartError,
    AttackRunError,
    BuildError,
    CloneError,
    DependencyInstallError,
    HealthCheckError,
    ScanCancelledException,
    SetupError,
)
from .finding import Finding, Severity
from .pr_integration import PRScanResult, run_pr_scan_and_report
from .service import AttackRunService
from .setup import (
    TargetInfo,
    clone_repo,
    clone_repos,
    install_and_build_services,
    start_services,
)

__all__ = [
    # Core entities
    "AttackRun",
    "AttackRunStatus",
    "Stage",
    "TriggerType",
    "Finding",
    "Severity",
    "TargetInfo",
    # Service
    "AttackRunService",
    # PR integration
    "run_pr_scan_and_report",
    "PRScanResult",
    # Cancellation
    "register_pr_scan",
    "register_baseline_scan",
    "unregister_pr_scan",
    "unregister_baseline_scan",
    "is_cancelled",
    "ScanCancelledException",
    # Setup functions
    "clone_repo",
    "clone_repos",
    "install_and_build_services",
    "start_services",
    # Exceptions
    "AttackRunError",
    "SetupError",
    "CloneError",
    "DependencyInstallError",
    "BuildError",
    "AppStartError",
    "HealthCheckError",
    "AgentError",
    "AgentStartError",
    "AgentConnectionError",
    "AgentTimeoutError",
    "AgentProtocolError",
]
