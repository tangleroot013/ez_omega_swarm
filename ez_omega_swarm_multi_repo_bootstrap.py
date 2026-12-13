#!/usr/bin/env python3
"""Bootstrap and optionally push a multi-repo swarm workspace in Crostini."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys


@dataclass(frozen=True)
class RepoSpec:
    """Specification for a repository inside the swarm workspace."""

    name: str
    relative_path: str
    description: str


DEFAULT_SWARM_REPOS: tuple[RepoSpec, ...] = (
    RepoSpec("orchestrator", "repos/orchestrator", "Swarm task scheduler and coordinator"),
    RepoSpec("agents", "repos/agents", "Worker agent definitions and runtime"),
    RepoSpec("telemetry", "repos/telemetry", "Metrics, audit logs, and health probes"),
)


def run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Execute a git command in `cwd` and raise on non-zero exit."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=True,
    )


def ensure_git_identity(repo_dir: Path, author_name: str, author_email: str) -> None:
    """Ensure `user.name` and `user.email` are configured in `repo_dir`."""
    name_proc = subprocess.run(
        ["git", "config", "--get", "user.name"],
        cwd=repo_dir,
        text=True,
        capture_output=True,
    )
    if name_proc.returncode != 0 or not name_proc.stdout.strip():
        run_git(["config", "user.name", author_name], cwd=repo_dir)

    email_proc = subprocess.run(
        ["git", "config", "--get", "user.email"],
        cwd=repo_dir,
        text=True,
        capture_output=True,
    )
    if email_proc.returncode != 0 or not email_proc.stdout.strip():
        run_git(["config", "user.email", author_email], cwd=repo_dir)


def ensure_git_repo(
    repo_dir: Path,
    default_branch: str = "main",
    author_name: str = "Crostini Architect",
    author_email: str = "architect@crostini.local",
) -> None:
    """Initialize a git repository at `repo_dir` if one does not already exist."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    if not (repo_dir / ".git").exists():
        # Initialize with an explicit branch name to avoid ambiguous default branch warnings.
        run_git(["init", "-b", default_branch], cwd=repo_dir)
    ensure_git_identity(repo_dir, author_name=author_name, author_email=author_email)


def write_scaffold_files(repo_dir: Path, spec: RepoSpec) -> list[Path]:
    """Create starter files for a repository without overwriting existing files."""
    written: list[Path] = []
    (repo_dir / "src").mkdir(parents=True, exist_ok=True)
    (repo_dir / "tests").mkdir(parents=True, exist_ok=True)

    readme_path = repo_dir / "README.md"
    if not readme_path.exists():
        readme_path.write_text(f"# {spec.name}\n\n{spec.description}\n", encoding="utf-8")
        written.append(readme_path)

    module_path = repo_dir / "src" / "__init__.py"
    if not module_path.exists():
        module_path.write_text(f'"""Package entry for {spec.name}."""\n', encoding="utf-8")
        written.append(module_path)

    test_path = repo_dir / "tests" / "test_smoke.py"
    if not test_path.exists():
        test_path.write_text(
            f'"""Smoke test for {spec.name}."""\n\n\ndef test_import() -> None:\n    assert True\n',
            encoding="utf-8",
        )
        written.append(test_path)

    return written


def commit_if_dirty(repo_dir: Path, message: str) -> bool:
    """Stage all changes and create a commit if the working tree has changes."""
    status = run_git(["status", "--porcelain"], cwd=repo_dir)
    if not status.stdout.strip():
        return False
    run_git(["add", "--all"], cwd=repo_dir)
    run_git(["commit", "-m", message], cwd=repo_dir)
    return True


def configure_and_push_remote(target_dir: Path, remote_url: str, branch: str = "main") -> None:
    """Ensure `origin` points to `remote_url` and push `branch`."""
    remotes = run_git(["remote"], cwd=target_dir).stdout.splitlines()
    if "origin" in remotes:
        current_url = run_git(["remote", "get-url", "origin"], cwd=target_dir).stdout.strip()
        if current_url != remote_url:
            run_git(["remote", "set-url", "origin", remote_url], cwd=target_dir)
    else:
        run_git(["remote", "add", "origin", remote_url], cwd=target_dir)

    run_git(["push", "-u", "origin", branch], cwd=target_dir)


def bootstrap_workspace(
    target_dir: Path,
    push: bool,
    remote_url: str | None,
    branch: str,
    author_name: str,
    author_email: str,
) -> dict[str, object]:
    """Bootstrap the root workspace and all configured sub-repositories."""
    target_dir = target_dir.resolve()
    ensure_git_repo(
        target_dir,
        default_branch=branch,
        author_name=author_name,
        author_email=author_email,
    )

    manifest_path = target_dir / "swarm_manifest.json"
    created_repos: list[str] = []

    for spec in DEFAULT_SWARM_REPOS:
        repo_path = target_dir / spec.relative_path
        ensure_git_repo(
            repo_path,
            default_branch=branch,
            author_name=author_name,
            author_email=author_email,
        )
        write_scaffold_files(repo_path, spec)
        commit_if_dirty(repo_path, f"chore({spec.name}): initialize repository scaffold")
        created_repos.append(spec.relative_path)

    if not manifest_path.exists():
        manifest_payload = {
            "workspace": str(target_dir),
            "branch": branch,
            "repositories": [
                {
                    "name": repo.name,
                    "path": repo.relative_path,
                    "description": repo.description,
                }
                for repo in DEFAULT_SWARM_REPOS
            ],
        }
        manifest_path.write_text(json.dumps(manifest_payload, indent=2) + "\n", encoding="utf-8")

    root_committed = commit_if_dirty(target_dir, "chore: bootstrap ez_omega_swarm workspace")

    pushed = False
    if push:
        if not remote_url:
            raise ValueError("--remote-url is required when --push is specified.")
        configure_and_push_remote(target_dir, remote_url=remote_url, branch=branch)
        pushed = True

    return {
        "target": str(target_dir),
        "branch": branch,
        "repositories": created_repos,
        "root_committed": root_committed,
        "pushed": pushed,
        "remote_url": remote_url if pushed else None,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Bootstrap ez_omega_swarm repositories.")
    parser.add_argument(
        "--target",
        type=Path,
        default=Path.cwd(),
        help="Target workspace directory (default: current directory).",
    )
    parser.add_argument(
        "--branch",
        type=str,
        default="main",
        help="Git branch name to initialize and push (default: main).",
    )
    parser.add_argument(
        "--remote-url",
        type=str,
        default=None,
        help="Git remote URL for `origin` when --push is set.",
    )
    parser.add_argument(
        "--author-name",
        type=str,
        default="tangleroot013",
        help="Fallback Git user.name when unset in repo config.",
    )
    parser.add_argument(
        "--author-email",
        type=str,
        default="tangleroot013@users.noreply.github.com",
        help="Fallback Git user.email when unset in repo config.",
    )
    parser.add_argument(
        "--push",
        action="store_true",
        help="Push the target repository to `origin` after committing.",
    )
    return parser.parse_args(argv)


def main() -> int:
    """CLI entry point."""
    args = parse_args()
    try:
        summary = bootstrap_workspace(
            target_dir=args.target,
            push=args.push,
            remote_url=args.remote_url,
            branch=args.branch,
            author_name=args.author_name,
            author_email=args.author_email,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        print(f"error: git command failed ({exc.cmd}): {detail}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
