"""Image build / runtime verification for task_005 (Docker + compose dev/prod).

Slower than ``tests/test_docker_compose_config.py``: builds a real image (network needed
only for the first ``python:3.12-slim`` pull / package downloads - the base layer is
typically already cached locally) and runs a real (short-lived) container. Companion doc:
``.company/GTG-001/tests/testcases_005.md``.

Covers the DoD items that ``docker compose config`` cannot: "the image builds", "docker
history <image> contains no ENV with a token", and the edge case "a fake token -> the
container starts, the only failure is Telegram API token invalidity (not a code crash
loop)".

Skipped (not failed) when the ``docker`` CLI is unavailable on PATH, for portability to
environments without Docker.
"""

import shutil
import subprocess
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
IMAGE_TAG = "gmap-tg-task005-test:latest"
DOCKER_AVAILABLE = shutil.which("docker") is not None
PLACEHOLDER_TOKEN = "123456:test-token-placeholder"  # nosec - not a real secret

pytestmark = pytest.mark.skipif(not DOCKER_AVAILABLE, reason="docker CLI not found on PATH")


@pytest.fixture(scope="module")
def built_image():
    """Build the image once for this module's tests, then remove it.

    Deliberately does NOT raise/skip on a failed build: it stores the
    ``subprocess.CompletedProcess`` so ``test_image_builds_successfully`` reports a normal,
    readable pytest failure with the build log, and the two dependent tests below fail with
    an explicit "build failed, see test_image_builds_successfully" message instead of an
    unrelated-looking error.
    """
    result = subprocess.run(
        ["docker", "build", "-t", IMAGE_TAG, "."],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    try:
        yield result
    finally:
        if result.returncode == 0:
            subprocess.run(["docker", "rmi", "-f", IMAGE_TAG], capture_output=True, text=True, timeout=30)


def test_image_builds_successfully(built_image):
    assert built_image.returncode == 0, (
        f"`docker build -t {IMAGE_TAG} .` failed:\n--- stdout ---\n{built_image.stdout}\n--- stderr ---\n{built_image.stderr}"
    )


def test_docker_history_has_no_secret_env(built_image):
    if built_image.returncode != 0:
        pytest.fail("image build failed - see test_image_builds_successfully; cannot inspect docker history")

    result = subprocess.run(
        ["docker", "history", "--no-trunc", IMAGE_TAG],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, f"`docker history {IMAGE_TAG}` failed:\n{result.stderr}"

    for secret_name in ("TELEGRAM_BOT_TOKEN", "GOOGLE_MAPS_API_KEY"):
        assert secret_name not in result.stdout, (
            f"docker history for {IMAGE_TAG} must not mention {secret_name} in any layer "
            f"(a secret name baked into a layer means the secret itself could leak, even "
            f"if the value shown here is a placeholder)"
        )


def test_container_starts_without_crash_loop(built_image):
    """Edge case: a syntactically-valid but fake token must not crash the process itself.

    The container must stay up (blocked in aiogram's long-polling startup / retry loop,
    which will keep failing Telegram auth calls against the fake token) rather than exit
    immediately with a Python traceback from our own code. Works with or without outbound
    network access from the test runner: aiogram's polling loop catches and retries on
    network errors too, it does not crash the process either way.
    """
    if built_image.returncode != 0:
        pytest.fail("image build failed - see test_image_builds_successfully; cannot run container")

    proc = subprocess.Popen(
        [
            "docker",
            "run",
            "--rm",
            "-e",
            f"TELEGRAM_BOT_TOKEN={PLACEHOLDER_TOKEN}",
            "-e",
            "LOG_LEVEL=INFO",
            IMAGE_TAG,
        ],
        cwd=REPO_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        time.sleep(4)
        early_exit_code = proc.poll()
        if early_exit_code is not None:
            output = proc.stdout.read() if proc.stdout else ""
            pytest.fail(
                f"container exited early (code {early_exit_code}) instead of staying up on "
                f"a fake-but-valid-shape token - looks like a code crash, not an expected "
                f"Telegram auth failure:\n{output}"
            )
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        else:
            proc.wait(timeout=5)
