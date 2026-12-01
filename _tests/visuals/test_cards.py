"""Tests for edh/visuals/cards.py - logos embedded in cards, share labels, template rendering."""

# Standard library
import base64
from io import BytesIO

# Third-party
import pytest
from jinja2 import UndefinedError
from PIL import Image

# Local
from edh.exceptions import VisualError
from edh.visuals.cards import card_logo, format_share, render_template
from edh.visuals.models import CardLogo

from ..conftest import write_png


def _logo(path) -> CardLogo:
    """Build the card logo of an image that has one (fails the test otherwise)."""
    logo = card_logo(path)
    assert logo is not None
    return logo


def _decoded(logo: CardLogo):
    """Open the image embedded in a card logo."""
    return Image.open(BytesIO(base64.b64decode(logo.uri.removeprefix('data:image/png;base64,'))))


def test_card_logo_trims_margins_and_keeps_the_same_area(tmp_path):
    """Test that logos are cropped to their drawn content and sized to the same area, whatever their shape."""
    wide = _logo(write_png(tmp_path / 'wide.png', (100, 100), box=(10, 40, 90, 60)))  # 80x20 drawn, 4:1 → clamped
    square = _logo(write_png(tmp_path / 'square.png', (100, 100), box=(30, 30, 70, 70)))
    tall = _logo(write_png(tmp_path / 'tall.png', (90, 200)))
    thin = _logo(write_png(tmp_path / 'thin.png', (20, 200)))  # 1:10 → clamped
    assert _decoded(wide).size == (80, 20)
    assert _decoded(square).size == (40, 40)
    assert (square.width, square.height) == (1.0, 1.0)
    assert (wide.width, wide.height) == (1.581, 0.632)  # aspect clamped to 2.5
    assert (tall.width, tall.height) == (0.671, 1.491)  # aspect 0.45
    assert (thin.width, thin.height) == (0.632, 1.581)  # aspect clamped to 1 / 2.5
    for logo in (wide, square, tall, thin):
        assert logo.width * logo.height == pytest.approx(1, abs=0.002)


def test_card_logo_without_usable_image(tmp_path):
    """Test that a missing, fully transparent or unreadable logo is left out."""
    (tmp_path / 'broken.png').write_bytes(b'not a png')
    assert card_logo(None) is None
    assert card_logo(tmp_path / 'gone.png') is None
    assert card_logo(write_png(tmp_path / 'empty.png', (10, 10), box=(0, 0, 0, 0))) is None
    assert card_logo(tmp_path / 'broken.png') is None


@pytest.mark.parametrize(
    ('share', 'text'),
    [
        (0, '-'),
        (1, '100%'),
        (0.5, '50.0%'),
        (0.0001, '<0.1%'),
        (0.001, '0.1%'),
        (0.999, '99.9%'),
        (0.99999, '>99.9%'),
    ],
)
def test_format_share(share, text):
    """Test that 0% and 100% are kept for exact values, and shares beyond 0.1%-99.9% marked `<` / `>`."""
    assert format_share(share) == text


def test_render_template_escapes_and_requires_values(tmp_path):
    """Test that values are HTML-escaped, block tags leave no blank line, and a missing value fails."""
    (tmp_path / 'page.html.j2').write_text('{% for name in names %}\n<b>{{ name }}</b>\n{% endfor %}\n', 'utf-8')
    assert render_template(tmp_path, 'page.html.j2', {'names': ['<A&Co>']}) == '<b>&lt;A&amp;Co&gt;</b>\n'
    with pytest.raises(UndefinedError, match="'names' is undefined"):
        render_template(tmp_path, 'page.html.j2', {})


def test_render_template_merges_contexts_in_order(tmp_path):
    """Test that several contexts are read together, a later one winning on a shared name."""
    (tmp_path / 'page.html.j2').write_text('{{ brand }} {{ name }}', 'utf-8')
    assert render_template(tmp_path, 'page.html.j2', {'brand': 'EDH', 'name': 'old'}, {'name': 'new'}) == 'EDH new'


def test_render_template_missing(tmp_path):
    """Test that a missing template is a visual error naming the file."""
    with pytest.raises(VisualError, match=r'Missing card template .*absent\.html\.j2'):
        render_template(tmp_path, 'absent.html.j2', {})
