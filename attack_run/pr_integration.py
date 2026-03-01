import logging
from dataclasses import dataclass
from typing import Optional

from app.attack_run.attack_run import AttackRunStatus
from app.attack_run.cancellation import unregister_pr_scan
from app.attack_run.executor import execute_attack_run
from app.attack_run.finding import Finding
from app.attack_run.repository import AttackRunRepository
from app.github.client import GitHubClient, PRFile, ReviewComment
from app.pr_report.formatter import format_inline_comment, format_summary_comment
from app.workspace import AppConfig

logger = logging.getLogger(__name__)


@dataclass
class PRScanResult:
    """Result of a PR scan operation."""

    success: bool
    attack_run_id: str
    findings_count: int = 0
    error: Optional[str] = None


async def run_pr_scan_and_report(
    attack_run_id: str,
    workspace: AppConfig,
    repo_url: str,
    commit_sha: str,
    attack_run_repo: AttackRunRepository,
    github_client: GitHubClient,
    github_owner: str,
    github_repo: str,
    pr_number: int,
    check_run_id: Optional[int] = None,
    pr_files: Optional[list[PRFile]] = None,
) -> PRScanResult:
    """Execute a PR scan and report results to GitHub.

    Orchestrates:
    1. Execute attack run
    2. Format PR comment
    3. Post comment to PR
    4. Update check run status
    5. Add completion reaction

    Args:
        attack_run_id: ID of the attack run to execute.
        workspace: Workspace configuration.
        repo_url: Repository URL.
        commit_sha: Commit SHA to scan.
        attack_run_repo: Repository for attack run persistence.
        github_client: GitHub API client.
        github_owner: GitHub repository owner.
        github_repo: GitHub repository name.
        pr_number: Pull request number.
        check_run_id: Optional GitHub check run ID.
        pr_files: Optional list of PR files with diff patches (for inline comments).

    Returns:
        PRScanResult with success status and findings count.
    """
    # Extract changed filenames for executor (it only needs the list)
    changed_files = [f.filename for f in pr_files] if pr_files else None

    try:
        # 1. Execute the attack
        await execute_attack_run(
            attack_run_id=attack_run_id,
            workspace=workspace,
            repo_url=repo_url,
            commit_sha=commit_sha,
            repo=attack_run_repo,
            changed_files=changed_files,
        )

        # 2. Fetch completed attack run
        attack_run = await attack_run_repo.get(attack_run_id)
        if attack_run is None:
            logger.error("Attack run %s not found after execution", attack_run_id)
            return PRScanResult(
                success=False,
                attack_run_id=attack_run_id,
                error="Attack run not found after execution",
            )

        # 2a. Check if scan was cancelled (don't post anything)
        if attack_run.status == AttackRunStatus.CANCELLED:
            logger.info(
                "Scan %s was cancelled, skipping PR comments for %s/%s#%d",
                attack_run_id,
                github_owner,
                github_repo,
                pr_number,
            )
            return PRScanResult(
                success=True,  # Cancelled is not a failure
                attack_run_id=attack_run_id,
                findings_count=0,
            )

        # 3. Categorize findings for inline vs summary comments
        # Build map of file -> commentable lines from PR diff
        commentable_lines: dict[str, set[int]] = {}
        if pr_files:
            for pr_file in pr_files:
                commentable_lines[pr_file.filename] = pr_file.get_commentable_lines()

        # Split findings into categories:
        # - inlinable: has file/line AND line is in the PR diff (can post inline comment)
        # - outside_diff: has file/line but NOT in diff (show in summary)
        # - untraceable: no file/line info (show in summary)
        inlinable_findings: list[Finding] = []
        outside_diff_findings: list[Finding] = []
        untraceable_findings: list[Finding] = []

        for finding in attack_run.findings:
            if finding.file_path and finding.line_start:
                # Check if the line is in the PR diff (commentable)
                file_lines = commentable_lines.get(finding.file_path, set())
                if finding.line_start in file_lines:
                    inlinable_findings.append(finding)
                else:
                    outside_diff_findings.append(finding)
            else:
                untraceable_findings.append(finding)

        # Build existing findings list from baseline comparison data
        existing_findings: list[Finding] = []
        # Note: existing_findings_count is stored but not the actual findings

        # Fixed findings from attack run
        fixed_findings = attack_run.fixed_findings_details or []

        # 4. Post inline comments only for findings ON lines in the diff
        if inlinable_findings:
            inline_comments = _build_inline_comments(inlinable_findings)
            if inline_comments:
                try:
                    await github_client.create_review(
                        owner=github_owner,
                        repo=github_repo,
                        pr_number=pr_number,
                        commit_sha=commit_sha,
                        comments=inline_comments,
                    )
                    logger.info(
                        "Posted %d inline comments to %s/%s#%d",
                        len(inline_comments),
                        github_owner,
                        github_repo,
                        pr_number,
                    )
                except Exception as e:
                    logger.warning("Failed to post inline comments: %s", e)
                    # Move inlinable to outside_diff so they show in summary
                    outside_diff_findings.extend(inlinable_findings)
                    inlinable_findings = []

        # 5. Post summary comment
        summary_body = format_summary_comment(
            attack_run=attack_run,
            new_findings=inlinable_findings,  # Only those that got inline comments
            existing_findings=existing_findings,
            fixed_findings=fixed_findings,
            untraceable_findings=untraceable_findings,
            outside_diff_findings=outside_diff_findings,  # New: findings not in diff
            commit_sha=commit_sha,
            app_failed_to_start=attack_run.app_failed_to_start,
        )
        await github_client.post_pr_comment(
            owner=github_owner,
            repo=github_repo,
            pr_number=pr_number,
            body=summary_body,
        )

        # 6. Update check run with results (always neutral - inform, don't block)
        if check_run_id is not None:
            await _update_check_run(
                github_client=github_client,
                github_owner=github_owner,
                github_repo=github_repo,
                check_run_id=check_run_id,
                attack_run=attack_run,
                commit_sha=commit_sha,
            )

        # 7. Add completion reaction
        try:
            await github_client.add_pr_reaction(
                owner=github_owner,
                repo=github_repo,
                pr_number=pr_number,
                reaction="+1",
            )
        except Exception as e:
            logger.warning("Failed to add thumbs up reaction: %s", e)

        logger.info(
            "Posted security scan results to %s/%s#%d (%d new, %d existing, %d fixed)",
            github_owner,
            github_repo,
            pr_number,
            len(attack_run.findings),
            attack_run.existing_findings_count,
            attack_run.fixed_findings_count,
        )

        return PRScanResult(
            success=True,
            attack_run_id=attack_run_id,
            findings_count=len(attack_run.findings),
        )

    except Exception as e:
        logger.exception(
            "Failed to run attack or post comment for %s/%s#%d: %s",
            github_owner,
            github_repo,
            pr_number,
            e,
        )

        # Update check run with failure
        if check_run_id is not None:
            try:
                await github_client.update_check_run(
                    owner=github_owner,
                    repo=github_repo,
                    check_run_id=check_run_id,
                    conclusion="failure",
                    title="Security scan failed",
                    summary=f"An error occurred during the security scan:\n\n```\n{str(e)[:500]}\n```",
                )
            except Exception as update_error:
                logger.warning("Failed to update check run on error: %s", update_error)

        return PRScanResult(
            success=False,
            attack_run_id=attack_run_id,
            error=str(e),
        )

    finally:
        # Unregister scan from cancellation registry
        unregister_pr_scan(github_owner, github_repo, pr_number, attack_run_id)


def _build_inline_comments(findings: list[Finding]) -> list[ReviewComment]:
    """Build ReviewComment objects from traceable findings.

    Args:
        findings: Findings with file_path and line_start set.

    Returns:
        List of ReviewComment objects for create_review API.
    """
    comments: list[ReviewComment] = []

    for finding in findings:
        if not finding.file_path or not finding.line_start:
            continue

        body = format_inline_comment(finding)
        comments.append(
            ReviewComment(
                path=finding.file_path,
                line=finding.line_start,
                body=body,
            )
        )

    return comments


async def _update_check_run(
    github_client: GitHubClient,
    github_owner: str,
    github_repo: str,
    check_run_id: int,
    attack_run,
    commit_sha: str,
) -> None:
    """Update GitHub check run with scan results.

    Always uses "neutral" conclusion to inform without blocking merges.
    """
    new_count = len(attack_run.findings)
    existing_count = attack_run.existing_findings_count
    fixed_count = attack_run.fixed_findings_count

    # Always neutral - inform, don't block
    conclusion = "neutral"

    # Build informative title with counts
    title = f"Scan completed. Found {new_count} new, {existing_count} existing, {fixed_count} fixed."

    summary = f"Scanned commit `{commit_sha[:8]}`."

    try:
        await github_client.update_check_run(
            owner=github_owner,
            repo=github_repo,
            check_run_id=check_run_id,
            conclusion=conclusion,
            title=title,
            summary=summary,
        )
    except Exception as e:
        logger.warning("Failed to update check run: %s", e)
