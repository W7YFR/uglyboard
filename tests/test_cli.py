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


def test_serve_refuses_a_bad_port(tmp_path, capsys):
    assert cli.main(["serve", "--port", "70000", str(tmp_path)]) == 1
    assert "is not a port" in capsys.readouterr().err


def test_a_project_that_is_not_a_folder(tmp_path, capsys):
    assert cli.main(["build", str(tmp_path / "nope")]) == 1
    assert "is not a folder" in capsys.readouterr().err


def test_check_reports_problems_and_fails(tmp_path, capsys):
    (tmp_path / "netlist.toml").write_text('[[nets]]\nname = "A"\npins = ["U1.D0"]\n')
    assert cli.main(["check", "--offline", str(tmp_path)]) == 1
    out = capsys.readouterr()
    assert out.out.splitlines() == [
        "netlist.toml:1: net A: U1.D0 names part U1, which is not in the netlist.",
        "netlist.toml:1: net A: The net has one pin, so it connects nothing.",
    ]
    assert out.err.strip() == "Found 2 problems."


def test_build_writes_the_netlist_page(tmp_path, capsys):
    (tmp_path / "netlist.toml").write_text('title = "T"\n')
    assert cli.main(["build", str(tmp_path)]) == 0
    assert (tmp_path / "out" / "netlist.md").read_text().startswith("# T\n")
    assert "Wrote 1 file to" in capsys.readouterr().out


def test_console_script_runs():
    # The script pyproject.toml installs, next to the interpreter in the same environment.
    script = Path(sys.executable).parent / "uglyboard"
    done = subprocess.run([script, "--version"], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == f"uglyboard {__version__}"


def test_a_bad_out_setting_says_what_to_write(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text("[tool.uglyboard]\nout = 3\n")
    assert cli.main(["build", str(tmp_path)]) == 1
    assert 'out must be a folder name in quotes, as out = "out".' in capsys.readouterr().err
