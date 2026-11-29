import subprocess
import sys
from pathlib import Path

import pytest

from uglyboard import __version__, cli


def test_version_matches_the_package(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["--version"])
    assert done.value.code == 0
    assert capsys.readouterr().out.strip() == f"uglyboard {__version__}"


def test_help_lists_every_command(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["--help"])
    assert done.value.code == 0
    out = capsys.readouterr().out
    for name in cli.COMMANDS:
        assert name in out


def test_no_command_prints_help(capsys):
    assert cli.main([]) == 0
    assert "usage: uglyboard" in capsys.readouterr().out


@pytest.mark.parametrize("name", sorted(cli.COMMANDS))
def test_stub_commands_fail_and_say_so(name, capsys):
    assert cli.main([name]) == 1
    assert capsys.readouterr().err.strip() == f"uglyboard {name} is not built yet."


def test_console_script_runs():
    # The script pyproject.toml installs, next to the interpreter in the same environment.
    script = Path(sys.executable).parent / "uglyboard"
    done = subprocess.run([script, "--version"], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == f"uglyboard {__version__}"
