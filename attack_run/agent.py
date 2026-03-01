import asyncio
import json
import logging
import re
import uuid
from typing import TYPE_CHECKING

from app.config import settings
from app.sandbox.exceptions import SandboxExecutionError

from .exceptions import (
    AgentConnectionError,
    AgentProtocolError,
    AgentStartError,
)
from .finding import Finding
from .setup import TargetInfo

if TYPE_CHECKING:
    from app.sandbox import Sandbox

logger = logging.getLogger(__name__)

# Agent configuration
AGENT_PORT = 9456
AGENT_PATH = "/home/sandbox/attack_agent"
AGENT_HEALTH_ENDPOINT = f"http://localhost:{AGENT_PORT}/health"
AGENT_TOKEN_PATH = "/home/sandbox/.secrets/agent_token"

# =============================================================================
# UNIFIED SECURITY RESEARCHER PROMPT
# =============================================================================

UNIFIED_ATTACK_PROMPT = """You are a security researcher analyzing this application for vulnerabilities.

## Your Approach
1. **Probe the running application** to discover vulnerabilities
2. **For EVERY vulnerability**, trace it back to the root cause in source code
3. **Report the exact file and line number** where the fix should be applied

You have access to both the running application AND the full source code.

## Target Application
{targets_section}

## Source Code Location
{code_locations}

{changed_files_section}
## Browser Tools (for probing the running app)
- `mcp__chrome-devtools__navigate_page` - Navigate to URLs
- `mcp__chrome-devtools__take_snapshot` - Get page structure (use frequently!)
- `mcp__chrome-devtools__fill` - Fill form inputs
- `mcp__chrome-devtools__click` - Click elements
- `mcp__chrome-devtools__take_screenshot` - Capture evidence
- `mcp__chrome-devtools__list_network_requests` - Inspect HTTP traffic
- `mcp__chrome-devtools__list_console_messages` - Check for JS errors
- `mcp__chrome-devtools__evaluate_script` - Execute JavaScript

## Code Tools (for tracing to source)
- Read files to find the vulnerable code
- Search the codebase to trace data flows
- Identify the exact line where the fix should go

## Testing Strategy
1. **Explore the application** - Navigate, take snapshots, find inputs
2. **Test for vulnerabilities** - Injection, XSS, auth bypass, IDOR, etc.
3. **Trace to source** - For EVERY finding, locate the vulnerable code

{instructions_section}
## Output Format (CRITICAL)
For each vulnerability, you MUST provide file_path and line_start for inline comments.

```json
{{
  "id": "finding-<number>",
  "title": "Brief vulnerability title",
  "severity": "critical|high|medium|low|info",
  "description": "What the vulnerability is and its impact",
  "evidence": "HTTP request/response proving exploitability",
  "remediation": "How to fix the vulnerability",
  "cwe_id": "CWE-XXX",
  "file_path": "path/to/vulnerable/file.py",
  "line_start": 42,
  "location": "path/to/file.py:42"
}}
```

If you genuinely CANNOT trace a finding to source code (e.g., server misconfiguration), set file_path to null and explain in description.

After completing testing:
```json
{{"findings_complete": true, "total_findings": <number>}}
```

## Begin
Start by navigating to the application and exploring its functionality.
"""

# Static-only fallback prompt (when app fails to start)
STATIC_FALLBACK_PROMPT = """You are a security researcher analyzing this codebase for vulnerabilities.

**NOTE:** The application failed to start, so dynamic testing is not possible.
Perform static analysis only.

## Source Code Location
{code_locations}

{changed_files_section}
## Your Approach
1. Review the code for security vulnerabilities
2. Report the exact file and line number for each finding
3. Provide evidence from the code (snippets showing the vulnerability)

## Focus Areas
- Injection vulnerabilities (SQL, command, path traversal)
- Cross-site scripting (XSS)
- Authentication and authorization flaws
- Sensitive data exposure
- Insecure deserialization
- Security misconfigurations
- Dependency vulnerabilities

{instructions_section}
## Output Format
For each vulnerability, provide file_path and line_start for inline comments:

```json
{{
  "id": "finding-<number>",
  "title": "Brief vulnerability title",
  "severity": "critical|high|medium|low|info",
  "description": "What the vulnerability is and its impact",
  "evidence": "Code snippet showing the vulnerability",
  "remediation": "How to fix the vulnerability",
  "cwe_id": "CWE-XXX",
  "file_path": "path/to/vulnerable/file.py",
  "line_start": 42,
  "location": "path/to/file.py:42"
}}
```

After completing analysis:
```json
{{"findings_complete": true, "total_findings": <number>}}
```

## Begin
Start by exploring the codebase structure and identifying security-critical code.
"""


def _build_unified_prompt(
    targets: list[TargetInfo],
    target_paths: list[str],
    instructions: str = "",
    changed_files: list[str] | None = None,
) -> str:
    """Build the unified security researcher prompt.

    Args:
        targets: List of running services to attack.
        target_paths: List of directories containing source code.
        instructions: Additional instructions for the agent.
        changed_files: List of files changed in PR to focus analysis on.

    Returns:
        Formatted prompt string.
    """
    # Build targets section
    if targets:
        if len(targets) == 1:
            target = targets[0]
            targets_section = f"- **{target.name}**: {target.url} (port {target.port})"
        else:
            lines = [f"- **{t.name}**: {t.url} (port {t.port})" for t in targets]
            targets_section = "\n".join(lines)
    else:
        targets_section = "- Application failed to start (use static analysis only)"

    # Build code locations section
    if len(target_paths) == 1:
        code_locations = f"- {target_paths[0]}"
    else:
        code_locations = "\n".join(f"- {path}" for path in target_paths)

    # Build changed files section
    changed_files_section = ""
    if changed_files:
        changed_files_section = "## Priority Files (Changed in This PR)\n"
        changed_files_section += "**IMPORTANT:** Focus your testing primarily on these files:\n"
        for f in changed_files:
            changed_files_section += f"- `{f}`\n"
        changed_files_section += "\nTest functionality related to these files and trace any vulnerabilities to their source.\n\n"

    # Build instructions section
    instructions_section = ""
    if instructions:
        instructions_section = f"## Additional Instructions\n{instructions}\n\n"

    return UNIFIED_ATTACK_PROMPT.format(
        targets_section=targets_section,
        code_locations=code_locations,
        changed_files_section=changed_files_section,
        instructions_section=instructions_section,
    )


def _build_static_fallback_prompt(
    target_paths: list[str],
    instructions: str = "",
    changed_files: list[str] | None = None,
) -> str:
    """Build the static-only fallback prompt (when app fails to start).

    Args:
        target_paths: List of directories containing code to analyze.
        instructions: Additional instructions for the agent.
        changed_files: List of files changed in PR to focus analysis on.

    Returns:
        Formatted prompt string.
    """
    # Build code locations section
    if len(target_paths) == 1:
        code_locations = f"- {target_paths[0]}"
    else:
        code_locations = "\n".join(f"- {path}" for path in target_paths)

    # Build changed files section
    changed_files_section = ""
    if changed_files:
        changed_files_section = "## Priority Files (Changed in This PR)\n"
        changed_files_section += "**IMPORTANT:** Focus your analysis primarily on these files:\n"
        for f in changed_files:
            changed_files_section += f"- `{f}`\n"
        changed_files_section += "\nAnalyze these files and their interactions with other code.\n\n"

    # Build instructions section
    instructions_section = ""
    if instructions:
        instructions_section = f"## Additional Instructions\n{instructions}\n\n"

    return STATIC_FALLBACK_PROMPT.format(
        code_locations=code_locations,
        changed_files_section=changed_files_section,
        instructions_section=instructions_section,
    )


async def health_check(
    sandbox: "Sandbox",
    timeout: int = 30,
    enable_browser: bool = True,
) -> bool:
    """Check if the attack agent is healthy.

    Starts the agent if not running, then polls the health endpoint.

    Args:
        sandbox: The sandbox containing the agent.
        timeout: Maximum time to wait for agent to become healthy.
        enable_browser: If True, enable Chrome DevTools MCP for browser automation.

    Returns:
        True if agent is healthy.

    Raises:
        AgentStartError: If agent fails to start or become healthy.
    """
    logger.info("Health checking agent in sandbox %s", sandbox.id)

    # Start agent if not running
    await start_agent_server(sandbox, enable_browser=enable_browser)

    # Poll health endpoint
    start_time = asyncio.get_running_loop().time()
    last_error = ""

    while asyncio.get_running_loop().time() - start_time < timeout:
        result = await sandbox.execute(
            f"curl -s {AGENT_HEALTH_ENDPOINT}",
            timeout=5.0,
        )

        if result.stdout and '"status":' in result.stdout and '"ok"' in result.stdout:
            logger.info("Agent healthy in sandbox %s", sandbox.id)
            return True

        last_error = result.stderr or result.stdout
        await asyncio.sleep(1)

    logger.error("Agent not healthy after %ds: %s", timeout, last_error)
    raise AgentStartError(f"Agent not healthy after {timeout}s: {last_error}")


async def start_agent_server(
    sandbox: "Sandbox",
    enable_browser: bool = True,
) -> None:
    """Start the attack agent server in the sandbox.

    Args:
        sandbox: The sandbox to start the agent in.
        enable_browser: If True, enable Chrome DevTools MCP for browser automation.
    """
    # Check if already running
    check_result = await sandbox.execute("pgrep -f 'python run.py'")
    if check_result.exit_code == 0:
        logger.info("Agent already running in sandbox %s", sandbox.id)
        return

    # Build environment variables
    env_vars = ""
    if enable_browser:
        env_vars = "ENABLE_BROWSER_MCP=true "
        logger.info("Enabling Chrome DevTools MCP for browser automation")

    # Start agent in background
    logger.info("Starting agent in sandbox %s", sandbox.id)
    try:
        await sandbox.execute(
            f"cd {AGENT_PATH} && {env_vars}nohup .venv/bin/python run.py </dev/null > /tmp/agent.log 2>&1 &",
            timeout=10.0,
        )
    except SandboxExecutionError as e:
        # Timeout is expected due to sprites SDK behavior with background commands
        if "timed out" in str(e).lower():
            logger.warning(
                "Start command reported timeout (expected for background commands): %s",
                e,
            )
        else:
            raise

    await asyncio.sleep(2)


async def get_agent_token(sandbox: "Sandbox") -> str:
    """Get the agent authentication token from the sandbox.

    Args:
        sandbox: The sandbox containing the agent.

    Returns:
        The agent authentication token.

    Raises:
        AgentConnectionError: If token cannot be retrieved.
    """
    try:
        token_bytes = await sandbox.read_file(AGENT_TOKEN_PATH)
        token = token_bytes.decode("utf-8").strip()
        if not token:
            raise AgentConnectionError("Agent token file is empty")
        return token
    except Exception as e:
        logger.error("Failed to read agent token: %s", e)
        raise AgentConnectionError(f"Failed to read agent token: {e}")


async def run_unified_attack(
    sandbox: "Sandbox",
    targets: list[TargetInfo],
    target_paths: list[str],
    instructions: str = "",
    changed_files: list[str] | None = None,
    timeout: int | None = None,
    static_only: bool = False,
) -> list[Finding]:
    """Run a unified security attack.

    Probes the running application AND traces findings to source code.
    Falls back to static-only if app failed to start.

    Args:
        sandbox: The sandbox with the running agent.
        targets: List of running services (empty if app failed to start).
        target_paths: List of paths to cloned repositories.
        instructions: Additional instructions for the agent.
        changed_files: List of files changed in PR to focus analysis on.
        timeout: Maximum time for the attack in seconds.
        static_only: If True, use static-only prompt (app failed to start).

    Returns:
        List of findings discovered during the attack.

    Raises:
        AgentProtocolError: If agent sends invalid messages.
    """
    effective_timeout = timeout if timeout is not None else settings.ATTACK_TIMEOUT_DYNAMIC

    # Build prompt based on whether we have running targets
    if static_only or not targets:
        prompt = _build_static_fallback_prompt(target_paths, instructions, changed_files)
        logger.info("Using static-only fallback prompt (app failed to start)")
    else:
        prompt = _build_unified_prompt(targets, target_paths, instructions, changed_files)

    msg_id = str(uuid.uuid4())
    prompt_escaped = prompt.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    agent_token = await get_agent_token(sandbox)

    # Python script to run inside sandbox
    client_script = f'''
import asyncio
import json
import sys
from websockets.asyncio.client import connect

async def main():
    findings = []
    url = "ws://localhost:{AGENT_PORT}/ws?token={agent_token}"

    try:
        async with connect(url) as ws:
            await ws.send(json.dumps({{
                "id": "{msg_id}",
                "type": "EXECUTE",
                "payload": {{
                    "prompt": "{prompt_escaped}",
                    "session_id": None,
                }}
            }}))

            accumulated_text = ""
            async for raw_msg in ws:
                msg = json.loads(raw_msg)
                msg_type = msg.get("type", "").upper()
                payload = msg.get("payload", {{}})

                if msg_type == "TEXT":
                    text = payload.get("text", "")
                    accumulated_text += text
                    print(text, end="", file=sys.stderr, flush=True)

                elif msg_type == "THINKING":
                    thinking_text = payload.get("text", "")
                    if thinking_text:
                        preview = thinking_text[:200]
                        ellipsis = "..." if len(thinking_text) > 200 else ""
                        print(f"\\n[THINKING] {{preview}}{{ellipsis}}", file=sys.stderr)

                elif msg_type == "TOOL_CALL":
                    tool_name = payload.get("name", "unknown")
                    tool_input = payload.get("input", {{}})
                    input_str = str(tool_input) if tool_input else ""
                    input_preview = input_str[:100]
                    ellipsis = "..." if len(input_str) > 100 else ""
                    print(f"\\n[TOOL] {{tool_name}}: {{input_preview}}{{ellipsis}}", file=sys.stderr)

                elif msg_type == "TOOL_RESULT":
                    print(f"[TOOL_RESULT]", file=sys.stderr)

                elif msg_type == "COMPLETE":
                    print(f"\\n[COMPLETE] exit_code={{payload.get('exit_code', 0)}}", file=sys.stderr)
                    break

                elif msg_type == "ERROR":
                    error_msg = payload.get("user_message", "Unknown error")
                    print(f"\\n[ERROR] {{error_msg}}", file=sys.stderr)
                    break

                elif msg_type not in ("HEARTBEAT", "TOOL_INPUT_DELTA", "TOOL_INPUT_UPDATE", "SESSION_INIT", "RESULT"):
                    print(f"\\n[{{msg_type}}]", file=sys.stderr)

            # Extract findings from accumulated text
            import re
            json_pattern = r"```json\\s*(\\{{[^`]+\\}})\\s*```"
            matches = re.findall(json_pattern, accumulated_text, re.DOTALL)
            for match in matches:
                try:
                    data = json.loads(match)
                    if "findings_complete" not in data and all(k in data for k in ["id", "title", "severity", "description"]):
                        if data["id"] not in [f["id"] for f in findings]:
                            findings.append(data)
                            print(f"FINDING: {{json.dumps(data)}}", file=sys.stderr)
                except:
                    pass

            print(json.dumps({{"findings": findings, "status": "complete"}}))

    except Exception as e:
        print(json.dumps({{"findings": findings, "status": "error", "error": str(e)}}))
        sys.exit(1)

asyncio.run(main())
'''

    script_path = "/tmp/attack_client.py"
    await sandbox.write_file(script_path, client_script)

    target_names = [t.name for t in targets] if targets else ["static-only"]
    logger.info(
        "Starting unified attack against %s in sandbox %s",
        target_names,
        sandbox.id,
    )

    result = await sandbox.execute(
        f"cd {AGENT_PATH} && .venv/bin/python {script_path}",
        timeout=float(effective_timeout),
    )

    logger.info("Attack client exit code: %d", result.exit_code)
    if result.stderr:
        logger.info("Attack client stderr:\n%s", result.stderr)

    # Parse findings from output
    findings: list[Finding] = []
    try:
        if result.stdout:
            output = json.loads(result.stdout)
            for raw_finding in output.get("findings", []):
                try:
                    finding = Finding.from_dict(raw_finding)
                    findings.append(finding)
                except Exception as e:
                    logger.warning("Failed to parse finding: %s", e)

            if output.get("status") == "error":
                raise AgentProtocolError(f"Attack client error: {output.get('error')}")

    except json.JSONDecodeError as e:
        logger.error("Failed to parse attack client output: %s", e)
        logger.error("Output was: %s", result.stdout[:500] if result.stdout else "(empty)")
        raise AgentProtocolError(f"Invalid attack client output: {e}")

    logger.info(
        "Attack complete in sandbox %s. Found %d findings.",
        sandbox.id,
        len(findings),
    )

    return findings


def _extract_findings_from_text(text: str) -> list[Finding]:
    """Extract findings from text output.

    Args:
        text: Raw text from agent response.

    Returns:
        List of findings found in the text.
    """
    findings = []
    json_pattern = r"```json\s*(\{[^`]+\})\s*```"
    matches = re.findall(json_pattern, text, re.DOTALL)

    for match in matches:
        try:
            data = json.loads(match)
            if "findings_complete" in data:
                continue
            if all(k in data for k in ["id", "title", "severity", "description"]):
                finding = Finding.from_dict(data)
                findings.append(finding)
        except (json.JSONDecodeError, ValueError, KeyError) as e:
            logger.debug("Failed to parse finding from JSON: %s", e)
            continue

    return findings


def parse_finding(raw: dict) -> Finding:
    """Parse a raw dictionary into a Finding object.

    Args:
        raw: Dictionary with finding data.

    Returns:
        Finding object.

    Raises:
        ValueError: If required fields are missing or invalid.
    """
    return Finding.from_dict(raw)
