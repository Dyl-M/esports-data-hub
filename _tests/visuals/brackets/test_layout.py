"""Tests for edh/visuals/brackets/layout.py - where each match of a bracket is drawn."""

# Third-party
import pytest

# Local
from edh.brackets.bracket import BracketMatch, Source, from_lpdb
from edh.exceptions import VisualError
from edh.visuals.brackets.layout import Canvas, Heading, layout

from ...brackets.conftest import four_teams

# 4 rounds: columns 133.3 px apart from x = 10; 300 px of room minus headings and gap: 240 px for 3 matches
CANVAS = Canvas(
    width=500, height=400, side=10, top=50, bottom=50, box_width=80, row_height=10, heading_height=20, section_gap=20
)


def _match(match_id, first, second, lower=False):
    """A bracket match from its two `(kind, value)` slots."""
    return BracketMatch(match_id, lower, (Source(*first), Source(*second)))


def test_layout_four_teams():
    """Test the columns, the sections' centers, the grand final between both finals and the round names."""
    drawing = layout(from_lpdb(four_teams()), CANVAS)
    rounded = {match_id.removeprefix('B_'): (round(x, 3), round(y, 3)) for match_id, (x, y) in drawing.boxes.items()}
    assert rounded == {
        'R01-M001': (10, 110),  # upper: its widest round spread evenly below its headings (50 + 20)
        'R01-M002': (10, 190),
        'R02-M001': (143.333, 150),  # between its feeders
        'R02-M002': (143.333, 310),  # lower: below the upper section (2 pitches) and the gap
        'R03-M001': (276.667, 310),  # level with its only lower feeder
        'R04-M001': (410, 230),  # the grand final, between the upper and lower finals
    }
    assert drawing.headings == [
        Heading(10, 50, 'Upper Bracket Semifinals'),
        Heading(143.33333333333334, 50, 'Upper Bracket Final'),
        Heading(143.33333333333334, 250, 'Lower Bracket Semifinals'),
        Heading(276.6666666666667, 250, 'Lower Bracket Final'),
        Heading(410, 50, 'Grand Final'),
    ]


def test_layout_links_join_winners_to_their_slot():
    """Test the lines: from a match's right edge, turning just left of the next match, into its first or second slot."""
    links = layout(from_lpdb(four_teams()), CANVAS).links
    assert len(links) == 5  # the upper final's two feeders, the lower final's one, the grand final's two
    assert links[0] == 'M90.0,110.0 H129.3 V145.0 H143.3'
    assert links[1] == 'M90.0,190.0 H129.3 V155.0 H143.3'


def test_layout_rounds_before_the_widest():
    """Test that rounds before a section's widest one sit level with the match their winner goes to, back in turn."""
    bracket = [
        _match('B_R01-M001', ('seed', 'A'), ('seed', 'B')),
        _match('B_R02-M001', ('winner', 'B_R01-M001'), ('seed', 'C')),
        _match('B_R03-M001', ('seed', 'D'), ('seed', 'E')),
        _match('B_R03-M002', ('winner', 'B_R02-M001'), ('seed', 'F')),
        _match('B_R04-M001', ('winner', 'B_R03-M001'), ('winner', 'B_R03-M002')),
    ]
    boxes = layout(bracket, CANVAS).boxes
    assert boxes['B_R03-M002'][1] == pytest.approx(50 + 20 + 210)  # one section: 300 - 20 = 280 px for 2 matches
    assert boxes['B_R01-M001'][1] == boxes['B_R03-M002'][1]  # not spread from the top
    assert boxes['B_R02-M001'][1] == boxes['B_R03-M002'][1]
    assert boxes['B_R04-M001'][1] == pytest.approx((boxes['B_R03-M001'][1] + boxes['B_R03-M002'][1]) / 2)


def test_layout_round_names():
    """Test that a section's rounds are named from the end, `Round k` before the quarterfinals."""
    bracket = [_match('B_R01-M001', ('seed', 'A'), ('seed', 'B'))] + [
        _match(f'B_R0{number}-M001', ('winner', f'B_R0{number - 1}-M001'), ('seed', str(number)))
        for number in (2, 3, 4, 5)
    ]
    assert [heading.text for heading in layout(bracket, CANVAS).headings] == [
        'Upper Bracket Round 1',
        'Upper Bracket Round 2',
        'Upper Bracket Quarterfinals',
        'Upper Bracket Semifinals',
        'Upper Bracket Final',
    ]


def test_layout_matches_without_winner_links():
    """Test that matches neither fed by nor feeding the section's other matches are spread like the widest round."""
    bracket = [
        _match('B_R01-M001', ('seed', 'A'), ('seed', 'B')),  # its winner goes nowhere here
        _match('B_R02-M001', ('seed', 'C'), ('seed', 'D')),
        _match('B_R02-M002', ('seed', 'E'), ('seed', 'F')),
        _match('B_R03-M001', ('loser', 'B_R02-M001'), ('loser', 'B_R02-M002')),  # fed by losers only
    ]
    boxes = layout(bracket, CANVAS).boxes
    assert [boxes[match_id][1] for match_id in ('B_R01-M001', 'B_R02-M001', 'B_R03-M001')] == pytest.approx([140] * 3)


def test_layout_single_round():
    """Test that a single round fills the first column."""
    boxes = layout([_match('B_R01-M001', ('seed', 'A'), ('seed', 'B'))], CANVAS).boxes
    assert boxes == {'B_R01-M001': (10, pytest.approx(50 + 20 + 140))}


def test_layout_empty_bracket():
    """Test that an empty bracket cannot be drawn."""
    with pytest.raises(VisualError, match='empty bracket'):
        layout([], CANVAS)
