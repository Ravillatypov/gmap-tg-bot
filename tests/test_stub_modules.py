"""Importability smoke tests for the remaining resolver/keyboards stub modules.

`bot.resolver.detect` and `bot.resolver.url_parser` were implemented in task_002/task_003
(GTG-002) and are no longer empty placeholders — see tests/test_detect.py and
tests/test_url_parser.py for their real contract tests. `bot.deeplinks.builders` was
implemented in GTG-004 (task_001-task_003) and is no longer an empty placeholder either —
see tests/test_deeplinks.py for its real contract tests. The modules listed below are
still empty placeholders (no logic yet, `# TODO GTG-002+`). The only contract at this
stage is that each one is a valid, importable Python module.
"""

import importlib

import pytest

STUB_MODULE_NAMES = [
    "bot.resolver.shortlink",
    "bot.resolver.resolve_api",
    "bot.replies.keyboards",
]


@pytest.mark.parametrize("module_name", STUB_MODULE_NAMES)
def test_stub_module_imports_without_error(module_name: str) -> None:
    module = importlib.import_module(module_name)

    assert module is not None
