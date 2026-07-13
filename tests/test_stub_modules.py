"""Importability smoke tests for the remaining resolver/deeplinks stub modules.

`bot.resolver.detect`, `bot.resolver.url_parser`, `bot.resolver.shortlink`,
`bot.resolver.resolve_api` and `bot.resolver.__init__` were implemented in
task_002/task_003/GTG-003 and are no longer empty placeholders — see
tests/test_detect.py, tests/test_url_parser.py, tests/test_shortlink.py,
tests/test_resolve_api.py and tests/test_resolve.py for their real contract tests.
`bot.replies.keyboards` gained real logic in task_001/GTG-005 — see
tests/test_keyboards.py for its contract tests; it is removed from the list
below. The modules listed below are still empty placeholders (no logic yet,
`# TODO GTG-002+`). The only contract at this stage is that each one is a valid,
importable Python module.
"""

import importlib

import pytest

STUB_MODULE_NAMES = [
    "bot.deeplinks.builders",
    "bot.resolver.shortlink",
    "bot.resolver.resolve_api",
]


@pytest.mark.parametrize("module_name", STUB_MODULE_NAMES)
def test_stub_module_imports_without_error(module_name: str) -> None:
    module = importlib.import_module(module_name)

    assert module is not None
