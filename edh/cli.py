"""Command line helpers shared by the entry points."""

# Standard library
import argparse


def command_parser(module: str, doc: str | None) -> argparse.ArgumentParser:
    """Create the argument parser of an entry point run as `python -m <module>`.

    Args:
        module: The module's dotted name (e.g. `edh.scenarios.run`).
        doc: The module's docstring: its first line describes the command (no description without one).

    Returns:
        A parser without arguments yet.
    """
    return argparse.ArgumentParser(prog=f'python -m {module}', description=doc.splitlines()[0] if doc else None)
