#!/usr/bin/env python3
"""Scaffold a resilient ez_omega_swarm workspace and optional backend tests."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys


@dataclass(frozen=True)
class ModuleSpec:
    """Definition of a workspace component directory and starter files."""

    name: str
    rel_dir: str
    summary: str


COMPONENTS: tuple[ModuleSpec, ...] = (
    ModuleSpec("orchestrator", "orchestrator", "Swarm coordination and task dispatch."),
    ModuleSpec("agents", "agents", "Autonomous worker agent definitions."),
    ModuleSpec("telemetry", "telemetry", "Health checks and structured event logging."),
    ModuleSpec("backend", "backend", "API service layer and test suite."),
)


def run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run a git command in `cwd` and raise on non-zero exit."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=True,
    )


def ensure_git_repo(
    target_dir: Path,
    branch: str,
    user_name: str,
    user_email: str,
    disable_gpg_sign: bool,
) -> None:
    """Initialize git if needed and ensure local identity and signing settings are valid."""
    target_dir.mkdir(parents=True, exist_ok=True)
    if not (target_dir / ".git").exists():
        run_git(["init", "-b", branch], cwd=target_dir)

    name_check = subprocess.run(
        ["git", "config", "--get", "user.name"],
        cwd=target_dir,
        text=True,
        capture_output=True,
    )
    if name_check.returncode != 0 or not name_check.stdout.strip():
        run_git(["config", "user.name", user_name], cwd=target_dir)

    email_check = subprocess.run(
        ["git", "config", "--get", "user.email"],
        cwd=target_dir,
        text=True,
        capture_output=True,
    )
    if email_check.returncode != 0 or not email_check.stdout.strip():
        run_git(["config", "user.email", user_email], cwd=target_dir)

    if disable_gpg_sign:
        run_git(["config", "commit.gpgsign", "false"], cwd=target_dir)


def write_if_missing(path: Path, content: str) -> bool:
    """Write `content` to `path` only if `path` does not already exist."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def scaffold_workspace(target_dir: Path) -> list[str]:
    """Create component packages, tests, and manifest without clobbering existing files."""
    created: list[str] = []

    for comp in COMPONENTS:
        comp_dir = target_dir / comp.rel_dir
        if write_if_missing(comp_dir / "__init__.py", f'"""{comp.summary}"""\n'):
            created.append(f"{comp.rel_dir}/__init__.py")
        if write_if_missing(
            comp_dir / "service.py",
            (
                f'"""Core logic for {comp.name}."""\n\n'
                "from __future__ import annotations\n\n\n"
                "def ping() -> dict[str, str]:\n"
                f'    """Return health status for {comp.name}."""\n'
                f'    return {{"component": "{comp.name}", "status": "ok"}}\n'
            ),
        ):
            created.append(f"{comp.rel_dir}/service.py")

    backend_dir = target_dir / "backend"
    if write_if_missing(backend_dir / "requirements.txt", "pytest>=8.0.0\n"):
        created.append("backend/requirements.txt")

    if write_if_missing(
        backend_dir / "tests" / "test_health.py",
        (
            '"""Unit tests for workspace components."""\n\n'
            "from __future__ import annotations\n\n"
            "from backend.service import ping as backend_ping\n"
            "from orchestrator.service import ping as orchestrator_ping\n\n\n"
            "def test_services_healthy() -> None:\n"
            '    """Verify service health payloads."""\n'
            '    assert orchestrator_ping()["status"] == "ok"\n'
            '    assert backend_ping()["status"] == "ok"\n'
        ),
    ):
        created.append("backend/tests/test_health.py")

    if write_if_missing(
        target_dir / "pyproject.toml",
        (
            "[build-system]\n"
            'requires = ["setuptools>=68.0"]\n'
            'build-backend = "setuptools.build_meta"\n\n'
            "[project]\n"
            'name = "ez-omega-swarm"\n'
            'version = "0.1.0"\n'
            'description = "Crostini multi-agent swarm workspace"\n'
            'requires-python = ">=3.10"\n\n'
            "[tool.pytest.ini_options]\n"
            'pythonpath = ["."]\n'
            'testpaths = ["backend/tests"]\n'
        ),
    ):
        created.append("pyproject.toml")

    manifest_data = {
        "workspace": target_dir.name,
        "components": [
            {"name": c.name, "path": c.rel_dir, "summary": c.summary} for c in COMPONENTS
        ],
    }
    if write_if_missing(
        target_dir / "swarm_manifest.json",
        json.dumps(manifest_data, indent=2) + "\n",
    ):
        created.append("swarm_manifest.json")

    return created


def commit_and_optional_push(
    target_dir: Path,
    branch: str,
    commit_message: str,
    push: bool,
    remote_url: str | None,
) -> dict[str, object]:
    """Stage changes, commit if dirty, and optionally push to `origin`."""
    status = run_git(["status", "--porcelain"], cwd=target_dir)
    committed = False
    if status.stdout.strip():
        run_git(["add", "--all"], cwd=target_dir)
        run_git(["commit", "-m", commit_message], cwd=target_dir)
        committed = True

    pushed = False
    if push:
        remotes = run_git(["remote"], cwd=target_dir).stdout.splitlines()
        if remote_url:
            if "origin" in remotes:
                run_git(["remote", "set-url", "origin", remote_url], cwd=target_dir)
            else:
                run_git(["remote", "add", "origin", remote_url], cwd=target_dir)
        elif "origin" not in remotes:
            raise ValueError("No `origin` remote configured; pass --remote-url or omit --push.")

        run_git(["push", "-u", "origin", branch], cwd=target_dir)
        pushed = True

    return {"committed": committed, "pushed": pushed, "branch": branch}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(description="Generate ez_omega_swarm workspace.")
    parser.add_argument("--target", type=Path, default=Path.cwd(), help="Target repository root.")
    parser.add_argument("--branch", type=str, default="main", help="Git branch name.")
    parser.add_argument(
        "--message",
        type=str,
        default="feat: scaffold resilient ez_omega_swarm workspace",
        help="Commit message when changes are present.",
    )
    parser.add_argument("--remote-url", type=str, default=None, help="Optional remote URL.")
    parser.add_argument("--push", action="store_true", help="Push branch to `origin`.")
    parser.add_argument(
        "--user-name",
        type=str,
        default="tangleroot013",
        help="Fallback git user.name if unset.",
    )
    parser.add_argument(
        "--user-email",
        type=str,
        default="tangleroot013@users.noreply.github.com",
        help="Fallback git user.email if unset.",
    )
    parser.add_argument(
        "--no-gpg-sign",
        action="store_true",
        default=True,
        help="Set commit.gpgsign=false in repo config to avoid TTY pinentry errors.",
    )
    return parser.parse_args(argv)


def main() -> int:
    """CLI entry point."""
    args = parse_args()
    target_dir = args.target.resolve()

    try:
        ensure_git_repo(
            target_dir=target_dir,
            branch=args.branch,
            user_name=args.user_name,
            user_email=args.user_email,
            disable_gpg_sign=args.no_gpg_sign,
        )
        created_files = scaffold_workspace(target_dir=target_dir)
        git_summary = commit_and_optional_push(
            target_dir=target_dir,
            branch=args.branch,
            commit_message=args.message,
            push=args.push,
            remote_url=args.remote_url,
        )
    except (subprocess.CalledProcessError, ValueError, OSError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        print(f"error: {detail}".strip(), file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "target": str(target_dir),
                "created_files": created_files,
                **git_summary,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
