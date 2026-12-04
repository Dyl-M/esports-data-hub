"""Tests for the command line helpers."""

# Local
from edh.cli import command_parser


def test_command_parser():
    """The parser names the command after its module and describes it with the docstring's first line."""
    parser = command_parser('edh.example.run', 'Do the thing.\n\nMore details.')

    assert parser.prog == 'python -m edh.example.run'
    assert parser.description == 'Do the thing.'
    assert parser.parse_args([]).__dict__ == {}


def test_command_parser_without_docstring():
    """A module without docstring gets no description."""
    assert command_parser('edh.example.run', None).description is None
