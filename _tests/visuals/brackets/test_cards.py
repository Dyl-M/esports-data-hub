"""Tests for edh/visuals/brackets/cards.py - the predicted bracket (no browser)."""

# Standard library
import datetime as dt
from dataclasses import replace

# Third-party
import pytest
from PIL import Image

# Local
from edh.brackets.bracket import Result, from_lpdb
from edh.brackets.simulate import SeriesChance, predicted_path, with_results
from edh.visuals.brackets.cards import BracketOutlook, CardInfo, bracket_context, export_bracket_cards, render_bracket
from edh.visuals.models import Logos, Theme

from ...brackets.conftest import four_teams

pytestmark = pytest.mark.usefixtures('visual_files')  # placeholder brand files

STRENGTH = {'A': 4, 'B': 3, 'C': 2, 'D': 1}
PLAYED = {'B_R01-M001': Result(('A', 'D'), 'A', ('3', '1'), dt.date(2026, 12, 9))}
INFO = CardInfo(
    event='Cup',
    season='Circuit 2027',
    wiki='rocketleague',
    format_rule='Double elimination · Bo7',
    method_note='Elo on players',
    as_of=dt.date(2026, 12, 10),
    organizers=('NEO',),
)


def _chance(first, second, _match):
    """The stronger team wins 3 times in 4."""
    return 0.75 if STRENGTH[first] > STRENGTH[second] else 0.25


def _outlook(chance: SeriesChance = _chance, played=None):
    """The 4-team bracket's outlook, A's first match played unless other results are given."""
    played = PLAYED if played is None else played
    return BracketOutlook(predicted_path(from_lpdb(four_teams()), with_results(chance, played)), played)


def _logo(path, color):
    """Write a square PNG logo of one color."""
    Image.new('RGBA', (8, 8), color).save(path)
    return path


# === Predicted bracket ===


def test_bracket_header():
    """Test the values around the bracket: size, game, circuit and date, matches left, source."""
    header = bracket_context(_outlook(), INFO)['header']
    assert (header['width'], header['height']) == (2560, 1440)
    assert header['eyebrow'] == 'Rocket League · Circuit 2027 · 10 Dec 2026'
    assert (header['event'], header['remaining']) == ('Cup', 5)
    assert (header['organizers'], header['credit'], header['method_note']) == (
        'NEO',
        'Liquipedia API / LPDB v3',
        'Elo on players',
    )
    assert header['event_logo'] is None


def test_bracket_boxes():
    """Test the boxes: the played match's score, then each side's chance, the favorite marked, top left placed."""
    context = bracket_context(_outlook(), INFO)
    boxes = context['boxes']
    assert len(boxes) == 6
    played = boxes[0]
    assert [(side.team, side.label, side.favorite, side.heat) for side in played.sides] == [
        ('A', '3', True, 1.0),
        ('D', '1', False, 0.0),
    ]
    upper_final = boxes[2]
    assert [(side.team, side.label, side.favorite) for side in upper_final.sides] == [
        ('A', '75%', True),
        ('B', '25%', False),
    ]
    assert (played.x, played.y) == (56, pytest.approx(250 + 34 + context['row_height'] * 0 + _pitch() / 2 - 27))
    assert context['box_width'] == 250
    assert len(context['links']) == 5
    assert context['headings'][-1].text == 'Grand Final'


def _pitch():
    """The 4-team bracket's room per match on the bracket canvas: 3 matches in both sections."""
    return (1440 - 250 - 125 - 2 * 34 - 30) / 3


@pytest.mark.parametrize(
    ('chance', 'labels'),
    [
        (1.0, ['100%', '0%']),
        (0.0, ['0%', '100%']),
        (0.999, ['>99%', '<1%']),
        (0.995, ['>99%', '<1%']),  # rounds to 100 and 0
        (0.994, ['99%', '1%']),
        (0.5, ['50%', '50%']),
    ],
)
def test_bracket_series_labels(chance, labels):
    """Test that only certain outcomes read 0% or 100%, near-certain ones `>99%` / `<1%`."""
    context = bracket_context(_outlook(lambda _first, _second, _match: chance, played={}), INFO)
    assert [side.label for side in context['boxes'][0].sides] == labels


def test_bracket_logos(tmp_path):
    """Test that the bracket shows teams' logos in color, and the event's."""
    logos = Logos(
        event=_logo(tmp_path / 'cup.png', (9, 9, 9, 255)), teams={'A': _logo(tmp_path / 'a.png', (200, 30, 30, 255))}
    )
    context = bracket_context(_outlook(), replace(INFO, logos=logos))
    sides = {side.team: side.logo for box in context['boxes'] for side in box.sides}
    assert sides['A'] is not None
    assert sides['A'].startswith('data:image/png;base64,')
    assert sides['B'] is None
    assert context['header']['event_logo'] is not None


def test_render_bracket():
    """Test that the real template draws every match, heading and link, the theme and the footer."""
    html = render_bracket(_outlook(), replace(INFO, theme=Theme(background='#061533')))
    assert html.count('class="box"') == 6
    assert html.count('class="head"') == 5
    assert html.count('<path d=') == 5
    assert '--c-bg: #061533;' in html
    assert 'Method: Most likely path</b> · Elo on players' in html
    assert 'Source: <b>NEO</b>' in html


def test_render_without_organizers():
    """Test that without organizers, the source is the data credit alone."""
    html = render_bracket(_outlook(), replace(INFO, organizers=()))
    assert 'Source: Liquipedia API / LPDB v3' in html


# === Export ===


def test_export_bracket_cards(tmp_path, fake_browser):
    """Test that the bracket is rendered at its size."""
    written = export_bracket_cards(_outlook(), INFO, tmp_path / 'cards')
    assert [path.name for path in written] == ['bracket.png']
    assert [page.viewport for page in fake_browser.pages] == [{'width': 2560, 'height': 1440}]
