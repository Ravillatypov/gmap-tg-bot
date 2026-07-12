"""Importability smoke tests for the resolver/deeplinks/keyboards stub modules.

task_003 scope: these are empty placeholder modules (no logic yet, `# TODO GTG-002+`).
The only contract at this stage is that each one is a valid, importable Python module.
"""

import importlib

import pytest

STUB_MODULE_NAMES = [
    "bot.resolver.detect",
    "bot.resolver.url_parser",
    "bot.resolver.shortlink",
    "bot.resolver.resolve_api",
    "bot.deeplinks.builders",
    "bot.replies.keyboards",
]


@pytest.mark.parametrize("module_name", STUB_MODULE_NAMES)
def test_stub_module_imports_without_error(module_name: str) -> None:
    module = importlib.import_module(module_name)

    assert module is not None
