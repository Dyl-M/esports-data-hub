"""Tests for edh/visuals/brackets/cards.py - the placement card and the predicted bracket (no browser)."""

# Standard library
import datetime as dt
from dataclasses import replace

# Third-party
import pytest
from PIL import Image

# Local
from edh.brackets.bracket import Result, from_lpdb
from edh.brackets.simulate import SeriesChance, predicted_path, simulate, with_results
from edh.exceptions import VisualError
from edh.visuals.brackets.cards import (
    BracketOutlook,
    CardInfo,
    bracket_context,
    export_bracket_cards,
    placements_context,
    render_bracket,
    render_placements,
)
from edh.visuals.models import Logos, Theme

from ...brackets.conftest import four_teams

pytestmark = pytest.mark.usefixtures('visual_files')  # placeholder brand files

STRENGTH = {'A': 4, 'B': 3, 'C': 2, 'D': 1}
PLAYED = {'B_R01-M001': Result('A', ('3', '1'), dt.date(2026, 12, 9))}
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
    bracket = from_lpdb(four_teams())
    series = with_results(chance, played)
    return BracketOutlook(simulate(bracket, series, samples=400, seed=1), predicted_path(bracket, series), played, 400)


def _logo(path, color):
    """Write a square PNG logo of one color."""
    Image.new('RGBA', (8, 8), color).save(path)
    return path


# === Placement card ===


def test_placements_header():
    """Test the values around the card: size, game, circuit and date, series left, simulations, source."""
    context = placements_context(_outlook(), INFO, 'portrait')
    header = context['header']
    assert (header['width'], header['height'], context['format']) == (1080, 1350, 'portrait')
    assert header['eyebrow'] == 'Rocket League · Circuit 2027 · 10 Dec 2026'
    assert (header['event'], header['remaining'], context['simulations']) == ('Cup', 5, '400')
    assert (header['organizers'], header['credit'], header['method_note']) == (
        'NEO',
        'Liquipedia API / LPDB v3',
        'Elo on players',
    )
    assert header['event_logo'] is None


def test_placements_rows_by_expected_place():
    """Test the rows: expected place order, placements best first, the most likely one outlined."""
    context = placements_context(_outlook(), INFO, 'square')
    assert context['labels'] == ['1', '2', '3', '4']
    [rows] = context['columns']
    assert [(row.position, row.team) for row in rows] == [(1, 'A'), (2, 'B'), (3, 'C'), (4, 'D')]
    first = rows[0]
    assert [cell.likely for cell in first.cells] == [True, False, False, False]
    assert first.expected == f'{sum(int(label) * share for label, share in _outlook().shares["A"].items()):.1f}'
    shares = _outlook().shares['A'].values()
    assert [cell.heat for cell in first.cells] == [round(min(share / 0.6, 1), 3) for share in shares]


def test_placements_dims_low_shares():
    """Test that shares below 5% are dimmed and a 0 share is a dash."""
    outlook = replace(_outlook(), shares={'A': {'1': 0.04, '2': 0.05, '3': 0.91, '4': 0.0}})
    [[row]] = placements_context(outlook, INFO, 'portrait')['columns']
    assert [(cell.label, cell.low) for cell in row.cells] == [
        ('4.0', True),
        ('5.0', False),
        ('91.0', False),
        ('-', True),
    ]


def test_placements_landscape_in_two_columns():
    """Test that the landscape card splits the teams in two columns, the first one longer for an odd count."""
    shares = {'C': {'1': 0.0, '2': 1.0}, 'A': {'1': 1.0, '2': 0.0}, 'B': {'1': 0.5, '2': 0.5}}
    columns = placements_context(replace(_outlook(), shares=shares), INFO, 'landscape')['columns']
    assert [[row.team for row in column] for column in columns] == [['A', 'B'], ['C']]


def test_placements_ties_by_name():
    """Test that teams with the same expected place are ordered by name."""
    shares = {'B': {'1': 0.5, '2': 0.5}, 'A': {'1': 0.5, '2': 0.5}}
    [rows] = placements_context(replace(_outlook(), shares=shares), INFO, 'portrait')['columns']
    assert [row.team for row in rows] == ['A', 'B']
    assert [cell.likely for cell in rows[0].cells] == [True, False]  # the best of equally likely placements


def test_placements_errors():
    """Test that an unknown format, or an outlook without teams, is a visual error."""
    with pytest.raises(VisualError, match='portrait, square, landscape'):
        placements_context(_outlook(), INFO, 'story')
    with pytest.raises(VisualError, match='without teams'):
        placements_context(replace(_outlook(), shares={}), INFO, 'portrait')


@pytest.mark.parametrize(('fmt', 'size'), [('portrait', (1080, 1350)), ('landscape', (1200, 675))])
def test_render_placements(fmt, size):
    """Test that the real template renders every team, the theme and the footer at the format's size."""
    info = replace(INFO, theme=Theme(background='#061533'))
    html = render_placements(_outlook(), info, fmt)
    assert f'<div class="frame {fmt}">' in html
    assert f'width: {size[0]}px; height: {size[1]}px' in html
    assert html.count('class="row"') == 4
    assert '--c-bg: #061533;' in html
    assert 'Method: Monte Carlo</b> · Elo on players' in html
    assert 'Source: <b>NEO</b>' in html


def test_render_without_organizers():
    """Test that without organizers, the source is the data credit alone."""
    html = render_placements(_outlook(), replace(INFO, organizers=()), 'square')
    assert 'Source: Liquipedia API / LPDB v3' in html


# === Predicted bracket ===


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
    assert (context['header']['width'], context['header']['height'], context['box_width']) == (2560, 1440, 250)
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
    """Test that the bracket shows teams' logos in color, the placement card as watermarks, both the event's."""
    logos = Logos(
        event=_logo(tmp_path / 'cup.png', (9, 9, 9, 255)), teams={'A': _logo(tmp_path / 'a.png', (200, 30, 30, 255))}
    )
    info = replace(INFO, logos=logos)
    sides = {side.team: side.logo for box in bracket_context(_outlook(), info)['boxes'] for side in box.sides}
    assert sides['A'] is not None
    assert sides['A'].startswith('data:image/png;base64,')
    assert sides['B'] is None
    [rows] = placements_context(_outlook(), info, 'portrait')['columns']
    assert rows[0].logo is not None
    assert rows[0].logo.uri != sides['A']  # grayscale watermark
    assert bracket_context(_outlook(), info)['header']['event_logo'] is not None


def test_render_bracket():
    """Test that the real template draws every match, heading and link, and escapes names."""
    outlook = _outlook()
    html = render_bracket(outlook, INFO)
    assert html.count('class="box"') == 6
    assert html.count('class="head"') == 5
    assert html.count('<path d=') == 5
    assert 'Method: Most likely path</b> · Elo on players' in html


# === Export ===


def test_export_bracket_cards(tmp_path, fake_browser):
    """Test that the placement card is rendered in every format, then the bracket, each at its size."""
    written = export_bracket_cards(_outlook(), INFO, tmp_path / 'cards')
    assert [path.name for path in written] == [
        'card_portrait.png',
        'card_square.png',
        'card_landscape.png',
        'bracket.png',
    ]
    assert [page.viewport for page in fake_browser.pages][-1] == {'width': 2560, 'height': 1440}
