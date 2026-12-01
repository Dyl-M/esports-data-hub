"""Pieces every card shares: brand files and logos embedded as data URIs, share labels, template rendering.

Brand images, icons, the font and the logos are embedded as data URIs, so a card renders offline. The brand files
(`paths.ASSETS_DIR`) are kept out of git: they exist only locally, and rendering without them raises VisualError.
Logos are cropped to their drawn content, and sized to cover the same area (a wide logo is wider and flatter, a tall
one narrower), so none looks smaller than the others.
"""

# Standard library
import base64
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypedDict

# Third-party
from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateNotFound

# Local
from .. import brand, paths
from ..exceptions import VisualError
from .constants import MAX_LOGO_ASPECT, MAX_SHOWN_PERCENT, MIN_SHOWN_PERCENT
from .logos import trimmed_logo
from .models import CardLogo, Theme


class BrandContext(TypedDict):
    """Brand values every card shows (see `brand_context`), under a card context's `brand` key."""

    font_uri: str
    avatar_uri: str
    brand_name: str
    socials: list[tuple[str, str]]


def render_template(folder: Path, name: str, *contexts: Mapping[str, Any]) -> str:
    """Render a card template (HTML-escaped, every value it uses required).

    Args:
        folder: Templates folder.
        name: Template file name.
        *contexts: Values the template displays, merged in order (a card's context after the parts it nests, such as
            its `brand`, so the template reads every value by its own name).

    Returns:
        The HTML page.

    Raises:
        VisualError: If the template is missing.
    """
    environment = Environment(
        loader=FileSystemLoader(folder), autoescape=True, undefined=StrictUndefined, trim_blocks=True
    )
    try:
        template = environment.get_template(name)
    except TemplateNotFound as error:
        raise VisualError(f'Missing card template {folder / name}') from error
    merged: dict[str, Any] = {}
    for context in contexts:
        merged.update(context)
    return template.render(merged)


def brand_context(theme: Theme) -> BrandContext:
    """Return the brand values every card shows: font, avatar, name and social handles (icons in the theme's text).

    Args:
        theme: The card's colors.

    Returns:
        `font_uri`, `avatar_uri`, `brand_name` and `socials` (icon data URI, handle).

    Raises:
        VisualError: If a brand file (kept out of git) is missing.
    """
    return {
        'font_uri': data_uri(paths.ASSETS_DIR / brand.FONT_FILE, 'font/ttf'),
        'avatar_uri': data_uri(paths.ASSETS_DIR / brand.AVATAR_FILE, 'image/png'),
        'brand_name': brand.BRAND_NAME,
        'socials': [(_icon_uri(icon, theme), handle) for icon, handle in brand.SOCIALS],
    }


def data_uri(path: Path, media_type: str) -> str:
    """Embed a brand file as a base64 data URI.

    Args:
        path: The file.
        media_type: Its media type.

    Returns:
        The data URI.

    Raises:
        VisualError: If the file is missing (the brand files are kept out of git).
    """
    return f'data:{media_type};base64,{base64.b64encode(_read_asset(path)).decode("ascii")}'


def card_logo(path: Path | None, *, watermark: bool = False) -> CardLogo | None:
    """Embed a logo, cropped to its drawn content and sized to cover a fixed area.

    Args:
        path: Logo file; None when the logo is unknown.
        watermark: Whether the logo is a team watermark (grayscale, dark logos lightened; see `trimmed_logo`).

    Returns:
        The card logo (aspect ratio clamped to `MAX_LOGO_ASPECT`); None when there is no usable logo.
    """
    logo = trimmed_logo(path, watermark=watermark) if path else None
    if logo is None:
        return None
    aspect = min(max(logo.aspect, 1 / MAX_LOGO_ASPECT), MAX_LOGO_ASPECT)
    uri = f'data:{logo.media_type};base64,{base64.b64encode(logo.content).decode("ascii")}'
    return CardLogo(uri=uri, width=round(math.sqrt(aspect), 3), height=round(1 / math.sqrt(aspect), 3))


def format_share(share: float) -> str:
    """Format a share as a percentage, keeping 0% and 100% for exact values only.

    Args:
        share: Share between 0 and 1.

    Returns:
        `-` for 0, `100%` for 1, `<0.1%` / `>99.9%` for shares that would otherwise round to them, else a
        percentage with one decimal.
    """
    if share == 0:
        return '-'
    if share == 1:
        return '100%'
    percent = share * 100
    if percent < MIN_SHOWN_PERCENT:
        return f'<{MIN_SHOWN_PERCENT}%'
    if percent > MAX_SHOWN_PERCENT:
        return f'>{MAX_SHOWN_PERCENT}%'
    return f'{percent:.1f}%'


def _read_asset(path: Path) -> bytes:
    """Read a brand file, raising VisualError when it is missing (the assets are kept out of git)."""
    try:
        return path.read_bytes()
    except FileNotFoundError as error:
        raise VisualError(
            f'Missing visual asset {path}: edh/assets/ is kept out of git, add the file locally'
        ) from error


def _icon_uri(icon: str, theme: Theme) -> str:
    """Embed a social icon (Simple Icons SVG) as a data URI, filled with the theme's text color."""
    svg = _read_asset(paths.ASSETS_DIR / 'icons' / f'{icon}.svg').decode('utf-8')
    colored = svg.replace('<svg ', f'<svg fill="{theme.text}" ', 1)
    return f'data:image/svg+xml;base64,{base64.b64encode(colored.encode("utf-8")).decode("ascii")}'
