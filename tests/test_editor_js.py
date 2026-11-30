"""The layout editor's own tests, in tests/js, run under node. The editor is JavaScript in the page, so its reading
and saving of layout.json are tested there, against a fake page and a fake server."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

JS_TESTS = Path(__file__).parent / "js" / "editor.test.mjs"


def test_the_editor_js_tests_pass():
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            pytest.fail("node is not on the PATH, and CI must run the editor's JavaScript tests.")
        pytest.skip("node is not on the PATH, so the editor's JavaScript tests in tests/js cannot run here.")
    done = subprocess.run([node, "--test", str(JS_TESTS)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
