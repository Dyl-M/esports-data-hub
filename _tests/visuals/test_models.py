"""Tests for edh/visuals/models.py - theme colors."""

# Third-party
import pytest

# Local
from edh.visuals.models import Theme


@pytest.mark.parametrize('color', ['#0443c8', '#0443C861', '#ABCDEF'])
def test_theme_accepts_hex_colors(color):
    """Test that themes take #rrggbb and #rrggbbaa colors."""
    assert Theme(background=color).background == color


@pytest.mark.parametrize('color', ['blue', '#fff', '#0443c8a', 'rgb(4, 67, 200)', '#0443c8 '])
def test_theme_rejects_other_colors(color):
    """Test that themes reject named, short and functional colors."""
    with pytest.raises(ValueError, match='theme color glow'):
        Theme(glow=color)
