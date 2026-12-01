"""Pytest configuration and shared fixtures for Esports Data Hub tests."""

# Standard library
import runpy
import sys
from pathlib import Path

# Third-party
import pytest
from PIL import Image

# Local
from edh import paths
from edh.scenarios.models import LeagueConfig, QualificationSlot, Series, Tiebreaker
from edh.visuals import export
from edh.visuals.outlook import card

# Test data directory
FIXTURES_DIR = Path(__file__).parent / 'fixtures'
CDF_DAY2_CSV = FIXTURES_DIR / 'cdf_slash_2026_day2.csv'
VISUALS_DIR = FIXTURES_DIR / 'visuals'  # placeholder brand files (assets/) and card template (templates/)


def module_exit_code(monkeypatch, module, argv):
    """Run a command line module as `python -m` would (a fresh copy as `__main__`); return its exit code."""
    monkeypatch.setattr(sys, 'argv', [module.rsplit('.', maxsplit=1)[-1], *argv])
    monkeypatch.delitem(sys.modules, module)  # run a fresh copy as __main__, not the imported one
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module(module, run_name='__main__')
    return exit_info.value.code


def make_series(round_, team_1, team_2, score_1=0, score_2=0, **kwargs):
    """Build a series; `finished` (keyword) defaults to True when a score is given, `goals` / `played_on` to None."""
    finished = kwargs.get('finished', score_1 > 0 or score_2 > 0)
    return Series(round_, team_1, team_2, score_1, score_2, finished, kwargs.get('goals'), kwargs.get('played_on'))


def write_png(path, size, box=None):
    """Write a transparent PNG of `size`, opaque white inside `box` (the whole image by default); return its path."""
    width, height = size
    image = Image.new('RGBA', size, (0, 0, 0, 0))
    image.paste((255, 255, 255, 255), box or (0, 0, width, height))
    image.save(path)
    return path


def make_league(tiebreakers=('matchscore', 'gamediff'), *, best_of=5, qualification=None, **kwargs):
    """Build a league format from tiebreaker identifiers."""
    slots = tuple(QualificationSlot(label, first, last) for label, (first, last) in (qualification or {}).items())
    return LeagueConfig(
        slug=kwargs.pop('slug', 'test_league'),
        name=kwargs.pop('name', 'Test League'),
        wiki='rocketleague',
        pagename='Test/League',
        best_of=best_of,
        tiebreakers=tuple(Tiebreaker.parse(value) for value in tiebreakers),
        qualification=slots,
        **kwargs,
    )


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Redirect paths.DATA_DIR to a temporary folder."""
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    return tmp_path


@pytest.fixture
def visual_files(monkeypatch):
    """Use the placeholder brand files (the real ones are kept out of git) and the context-printing card template."""
    monkeypatch.setattr(paths, 'ASSETS_DIR', VISUALS_DIR / 'assets')
    monkeypatch.setattr(card, 'TEMPLATES_DIR', VISUALS_DIR / 'templates')
    return VISUALS_DIR


class FakePage:
    """Records what is loaded and where the screenshot goes."""

    def __init__(self, browser, viewport):
        """Remember the viewport; register on the browser."""
        self.viewport = viewport
        self.html = None
        self.wait_until = None
        self.evaluated = []
        self.closed = False
        browser.pages.append(self)

    def set_content(self, html, wait_until):
        """Record the page HTML and what it waits for."""
        self.html, self.wait_until = html, wait_until

    def evaluate(self, script):
        """Record scripts run in the page."""
        self.evaluated.append(script)

    @staticmethod
    def screenshot(path):
        """Write a placeholder file where the PNG would go."""
        path.write_bytes(b'png')

    def close(self):
        """Record the page closing."""
        self.closed = True


class FakeBrowser:
    """Hands out fake pages, or fails on new_page when `error` is set."""

    def __init__(self):
        """Start with no page and no error."""
        self.error = None
        self.pages = []
        self.closed = False

    def new_page(self, viewport):
        """Open a fake page with the given viewport."""
        if self.error:
            raise self.error
        return FakePage(self, viewport)

    def close(self):
        """Record the browser closing."""
        self.closed = True


class FakePlaywright:
    """Stand-in for `sync_playwright()`: a context manager exposing `chromium.launch()`."""

    def __init__(self, browser):
        """Launch `browser` on `chromium.launch()`."""
        self.browser = browser
        self.chromium = self

    def __call__(self):
        """Mimic `sync_playwright()` returning the context manager."""
        return self

    def __enter__(self):
        """Enter the Playwright session."""
        return self

    def __exit__(self, *exc_info):
        """Leave the Playwright session."""

    def launch(self):
        """Return the fake browser."""
        return self.browser


@pytest.fixture
def fake_browser(monkeypatch):
    """Replace Playwright in the PNG export by a fake browser (set its `error` to make new pages fail)."""
    browser = FakeBrowser()
    monkeypatch.setattr(export, 'sync_playwright', FakePlaywright(browser))
    return browser


@pytest.fixture
def three_way_tie():
    """A-B-C each 2-1 (A>B>C>A between them), all beating D; full game diff ties A and B.

    Mini-league game diff: A +2, B 0, C -2. Full game diff: A +3, B +3, C +1, D -7.
    """
    return [
        make_series(1, 'A', 'B', 3, 0, goals=((2, 0), (1, 0), (3, 1))),
        make_series(1, 'C', 'D', 3, 0, goals=((1, 0), (2, 1), (4, 0))),
        make_series(2, 'B', 'C', 3, 0, goals=((3, 2), (1, 0), (2, 1))),
        make_series(2, 'A', 'D', 3, 2, goals=((1, 0), (0, 1), (2, 0), (0, 3), (5, 4))),
        make_series(3, 'C', 'A', 3, 2, goals=((1, 0), (0, 1), (2, 1), (0, 2), (3, 0))),
        make_series(3, 'B', 'D', 3, 0, goals=((1, 0), (1, 0), (1, 0))),
    ]
