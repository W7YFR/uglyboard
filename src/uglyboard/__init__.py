"""Plan hand-wired perfboard builds from a netlist."""

from importlib.metadata import version

# pyproject.toml holds the version. `make bump` moves it there and nowhere else.
__version__ = version("uglyboard")
