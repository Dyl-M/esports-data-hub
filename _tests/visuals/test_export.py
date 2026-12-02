"""Tests for edh/visuals/export.py - PNG export of HTML pages (fake Playwright)."""

# Third-party
import pytest
from playwright.sync_api import Error as PlaywrightError

# Local
from edh.exceptions import VisualError
from edh.visuals.export import export_pages

PAGES = {'a.png': ('<p>a</p>', (100, 50)), 'b.png': ('<p>b</p>', (30, 60))}


def test_export_pages_at_their_size(tmp_path, fake_browser):
    """Test that each page is loaded at its size, waits for fonts, closes, and lands in its file."""
    folder = tmp_path / 'cards' / 'day'  # created with its parents
    written = export_pages(PAGES, folder)
    assert written == [folder / 'a.png', folder / 'b.png']
    assert all(path.read_bytes() == b'png' for path in written)
    assert [(page.viewport, page.html) for page in fake_browser.pages] == [
        ({'width': 100, 'height': 50}, '<p>a</p>'),
        ({'width': 30, 'height': 60}, '<p>b</p>'),
    ]
    assert all(page.wait_until == 'load' for page in fake_browser.pages)
    assert all('document.fonts.ready' in page.evaluated[0] and page.closed for page in fake_browser.pages)
    assert fake_browser.closed


def test_export_pages_browser_error(tmp_path, fake_browser):
    """Test that a Playwright failure is a visual error pointing at the browser install, browser closed."""
    fake_browser.error = PlaywrightError('Executable does not exist')
    with pytest.raises(VisualError, match='playwright install --only-shell chromium'):
        export_pages(PAGES, tmp_path)
    assert fake_browser.closed
