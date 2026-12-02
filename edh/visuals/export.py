"""PNG export of cards with Playwright's headless Chromium.

The browser is installed once with `uv run playwright install --only-shell chromium`. Every page is rendered in one
browser session, at its exact pixel size.
"""

# Standard library
from collections.abc import Mapping
from pathlib import Path

# Third-party
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

# Local
from ..exceptions import VisualError


def export_pages(pages: Mapping[str, tuple[str, tuple[int, int]]], folder: Path) -> list[Path]:
    """Render HTML pages to PNG files, each at its own size.

    Args:
        pages: PNG file name -> (HTML page, (width, height) in pixels).
        folder: Target folder (created if needed).

    Returns:
        The PNG paths, in `pages` order.

    Raises:
        VisualError: If the browser is missing or fails.
    """
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                for name, (html, (width, height)) in pages.items():
                    page = browser.new_page(viewport={'width': width, 'height': height})
                    page.set_content(html, wait_until='load')
                    page.evaluate('document.fonts.ready.then(() => true)')
                    path = folder / name
                    page.screenshot(path=path)
                    page.close()
                    written.append(path)
            finally:
                browser.close()
    except PlaywrightError as error:
        raise VisualError(
            f'Card rendering failed: {error.message} '
            '(install the browser with `uv run playwright install --only-shell chromium`)'
        ) from error
    return written
