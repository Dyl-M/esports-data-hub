"""Tests for edh/visuals/outlook/export.py - outlook card PNGs (fake Playwright, plus one opt-in real render)."""

# Standard library
import struct
from datetime import date

# Third-party
import pytest

# Local
from edh.exceptions import VisualError
from edh.scenarios.engine import evaluate
from edh.scenarios.models import EventInfo
from edh.visuals import export
from edh.visuals.outlook.export import export_cards

from ...conftest import make_league, make_series

pytestmark = pytest.mark.usefixtures('visual_files')  # placeholder template and brand files

AS_OF = date(2026, 11, 4)


def _inputs():
    """A small evaluated league and its format."""
    league = make_league(qualification={'Top': (1, 1)})
    series = [make_series(1, 'A', 'B', 3, 0), make_series(2, 'B', 'C', 3, 0), make_series(3, 'C', 'A')]
    return evaluate(league, series), league


def test_export_cards_every_format(tmp_path, fake_browser):
    """Test that each format is rendered at its size and lands in card_<format>.png."""
    report, league = _inputs()
    folder = tmp_path / 'outlook' / AS_OF.isoformat() / 'exhaustive'  # created with its parents, as outlook_dir
    written = export_cards(report, league, EventInfo(), folder, as_of=AS_OF)
    assert [path.name for path in written] == ['card_portrait.png', 'card_square.png', 'card_landscape.png']
    assert [page.viewport for page in fake_browser.pages] == [
        {'width': 1080, 'height': 1350},
        {'width': 1080, 'height': 1080},
        {'width': 1200, 'height': 675},
    ]
    assert 'class="frame landscape"' in fake_browser.pages[2].html


def test_export_cards_builds_cards_before_opening_the_browser(tmp_path, monkeypatch):
    """Test that a card error (no qualification slot) is raised without starting the browser."""
    monkeypatch.setattr(export, 'sync_playwright', None)  # calling it would fail with a TypeError
    report, _ = _inputs()
    with pytest.raises(VisualError, match='no qualification slot'):
        export_cards(report, make_league(), EventInfo(), tmp_path, as_of=AS_OF)


@pytest.mark.browser
def test_export_cards_real_browser(tmp_path):
    """Test a real render with Chromium: one PNG per format, at the format's exact size."""
    report, league = _inputs()
    written = export_cards(report, league, EventInfo(organizers=('NEO',)), tmp_path, as_of=AS_OF)
    sizes = []
    for path in written:
        header = path.read_bytes()[:24]
        assert header[:8] == b'\x89PNG\r\n\x1a\n'
        sizes.append(struct.unpack('>II', header[16:24]))
    assert sizes == [(1080, 1350), (1080, 1080), (1200, 675)]
