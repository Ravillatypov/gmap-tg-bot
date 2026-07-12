"""Static/config verification for task_005 (Docker + compose dev/prod), spec sec 5.12-5.15.

RISK (medium, per repo adapter risk_map "compose*.yaml"): dev-only settings (bind-mount,
LOG_LEVEL=DEBUG, restart: "no") must never leak into the prod-merged config, and no secret
(TELEGRAM_BOT_TOKEN / GOOGLE_MAPS_API_KEY) may be baked into the image via Dockerfile
ARG/ENV. These tests are the automated regression layer behind
``.company/GTG-001/tests/testcases_005.md``.

Scope of THIS file: everything that does not require an actual ``docker build`` (fast,
no network needed) - ``docker compose config`` resolution and static file greps on
``Dockerfile`` / ``.dockerignore`` / ``.gitignore``. Actual image build, ``docker history``,
and container-run checks live in ``tests/test_docker_build.py`` (slower, needs network for
the first base-image pull).

All ``docker compose config``-based tests are skipped (not failed) when the ``docker`` CLI
itself is unavailable on PATH - this file must stay portable to environments without Docker,
even though it is expected to actually run wherever build-developer/build-reviewer work on
task_005 (docker daemon available locally per the task brief).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCKER_AVAILABLE = shutil.which("docker") is not None
PLACEHOLDER_TOKEN = "123456:test-token-placeholder"  # nosec - not a real secret, same shape as test_main_smoke.py

requires_docker = pytest.mark.skipif(not DOCKER_AVAILABLE, reason="docker CLI not found on PATH")

REQUIRED_DOCKERIGNORE_ENTRIES = [".env", ".git", "tests/", ".company/", "README.md", "__pycache__/"]


@pytest.fixture
def dotenv_for_compose():
    """Ensure a ``.env`` exists at repo root so ``env_file: .env`` resolves.

    Verified directly against the installed Docker Compose (v2.31): ``docker compose
    config`` hard-fails (exit code 14, "env file ... not found") if the referenced
    env_file is missing. A real developer ``.env`` is git-ignored and normally absent in a
    fresh checkout, so this fixture creates a throwaway one with a placeholder token if
    none exists yet, and removes only the file it created - a pre-existing real ``.env``
    (with a real token) is never touched or overwritten.
    """
    env_path = REPO_ROOT / ".env"
    created = False
    if not env_path.exists():
        env_path.write_text(f"TELEGRAM_BOT_TOKEN={PLACEHOLDER_TOKEN}\n")
        created = True
    try:
        yield env_path
    finally:
        if created:
            env_path.unlink(missing_ok=True)


def _compose_config(*compose_files: str) -> dict:
    """Run ``docker compose [-f FILE ...] config --format json`` and return the parsed dict.

    With no ``compose_files`` given, Compose auto-discovers and merges
    ``compose.yaml`` + ``compose.override.yaml`` (the dev "one command, zero flags" path -
    architecture.md sec "Deploy"). Passing any ``-f`` disables that auto-discovery, which is
    how the prod-profile tests below opt out of the dev overlay.
    """
    cmd = ["docker", "compose"]
    for f in compose_files:
        cmd += ["-f", f]
    cmd += ["config", "--format", "json"]
    result = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, f"`{' '.join(cmd)}` failed (compose file missing/invalid):\n{result.stderr}"
    return json.loads(result.stdout)


# ---------------------------------------------------------------------------
# DoD: dev profile (bare `docker compose config`, auto-merges compose.override.yaml)
# ---------------------------------------------------------------------------


@requires_docker
def test_dev_profile_bind_mounts_bot_directory(dotenv_for_compose):
    bot = _compose_config()["services"]["bot"]

    volumes = bot.get("volumes", [])
    assert any(v.get("target") == "/app/bot" and v.get("source", "").endswith("/bot") for v in volumes), (
        f"dev profile (compose.yaml + compose.override.yaml) must bind-mount ./bot to "
        f"/app/bot for live-reload, got volumes={volumes}"
    )


@requires_docker
def test_dev_profile_has_debug_log_level(dotenv_for_compose):
    bot = _compose_config()["services"]["bot"]

    assert bot.get("environment", {}).get("LOG_LEVEL") == "DEBUG", (
        f"dev profile must set LOG_LEVEL=DEBUG, got environment={bot.get('environment')}"
    )


@requires_docker
def test_dev_profile_restart_is_no(dotenv_for_compose):
    bot = _compose_config()["services"]["bot"]

    assert bot.get("restart") == "no", f'dev profile must have restart: "no" (fail fast), got {bot.get("restart")!r}'


# ---------------------------------------------------------------------------
# DoD / RISK (medium): prod profile must NOT inherit dev-only settings
# ---------------------------------------------------------------------------


@requires_docker
def test_prod_profile_has_no_bind_mount(dotenv_for_compose):
    bot = _compose_config("compose.yaml", "compose.prod.yaml")["services"]["bot"]

    assert not bot.get("volumes"), (
        f"prod profile (compose.yaml + compose.prod.yaml) must NOT bind-mount code - the "
        f"image must be self-contained, got volumes={bot.get('volumes')}"
    )


@requires_docker
def test_prod_profile_has_info_log_level(dotenv_for_compose):
    bot = _compose_config("compose.yaml", "compose.prod.yaml")["services"]["bot"]

    assert bot.get("environment", {}).get("LOG_LEVEL") == "INFO", (
        f"prod profile must set LOG_LEVEL=INFO, got environment={bot.get('environment')}"
    )


@requires_docker
def test_prod_profile_restart_is_unless_stopped(dotenv_for_compose):
    bot = _compose_config("compose.yaml", "compose.prod.yaml")["services"]["bot"]

    assert bot.get("restart") == "unless-stopped", (
        f"prod profile must have restart: unless-stopped (survive VPS reboot/crash without "
        f"an external supervisor), got {bot.get('restart')!r}"
    )


@requires_docker
def test_dev_and_prod_profiles_build_the_same_image(dotenv_for_compose):
    """DoD: "the same image serves both modes" - only env/mount may differ."""
    dev_bot = _compose_config()["services"]["bot"]
    prod_bot = _compose_config("compose.yaml", "compose.prod.yaml")["services"]["bot"]

    assert dev_bot.get("build") == prod_bot.get("build"), (
        f"dev and prod must resolve to the same build context/Dockerfile, got "
        f"dev={dev_bot.get('build')} prod={prod_bot.get('build')}"
    )


# ---------------------------------------------------------------------------
# Secrets never in build context / image: .dockerignore, .gitignore, Dockerfile grep
# ---------------------------------------------------------------------------


def test_dockerignore_excludes_secrets_and_dev_state():
    dockerignore_path = REPO_ROOT / ".dockerignore"
    assert dockerignore_path.exists(), ".dockerignore does not exist yet"

    lines = {
        line.strip().rstrip("/")
        for line in dockerignore_path.read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    }

    for entry in REQUIRED_DOCKERIGNORE_ENTRIES:
        assert entry.rstrip("/") in lines, f".dockerignore must exclude {entry!r} from the build context, got entries={lines}"


def test_gitignore_still_excludes_env():
    """Regression guard (task_001 baseline): .env must never be committed."""
    gitignore_lines = {line.strip() for line in (REPO_ROOT / ".gitignore").read_text().splitlines()}
    assert ".env" in gitignore_lines, ".gitignore must exclude .env"


def test_dockerfile_has_no_hardcoded_secrets():
    dockerfile_path = REPO_ROOT / "Dockerfile"
    assert dockerfile_path.exists(), "Dockerfile does not exist yet"
    content = dockerfile_path.read_text()

    for secret_name in ("TELEGRAM_BOT_TOKEN", "GOOGLE_MAPS_API_KEY"):
        assert secret_name not in content, (
            f"Dockerfile must not declare ARG/ENV {secret_name} - secrets are runtime-only "
            f"(env_file / VPS env), never baked into the image"
        )


def test_dockerfile_uses_slim_base_and_workdir_app():
    dockerfile_path = REPO_ROOT / "Dockerfile"
    assert dockerfile_path.exists(), "Dockerfile does not exist yet"
    content = dockerfile_path.read_text()

    assert "python:3.12-slim" in content, "Dockerfile base image must be python:3.12-slim per contract"
    assert "WORKDIR /app" in content, "Dockerfile must set WORKDIR /app per contract"
