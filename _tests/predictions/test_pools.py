"""Tests for edh/predictions/pools.py - regions and last-chance qualifiers from RLCS pages."""

# Third-party
import pytest

# Local
from edh.predictions.pools import Pools, SidePool, is_lcq, page_region

from .conftest import make_match, make_opponent

RLCS = 'Rocket_League_Championship_Series'
EU_OPEN = f'{RLCS}/2026/Europe/Open_1/Swiss_Group_A'
NA_OPEN = f'{RLCS}/2026/North_America/Open_1'
EU_LCQ = f'{RLCS}/2026/Last_Chance_Qualifier/Europe/Double_Elimination'
WORLDS = f'{RLCS}/2026'


@pytest.mark.parametrize(
    ('page', 'region'),
    [
        (EU_OPEN, 'Europe'),
        (f'{RLCS}/2026/Middle_East_and_North_Africa', 'Middle_East_and_North_Africa'),
        (f'{RLCS}/Club_Championship/2027/Kick-Off/Asia-Pacific', 'Asia-Pacific'),
        (WORLDS, None),
        (f'{RLCS}/2026/Paris_Major', None),
        (f'{RLCS}/2026/Europe_Tiebreaker', None),  # a region's name, not a segment of its own
        ('NEO/Coupe_de_France_Slash/2026/Europe', None),  # not an RLCS page
    ],
)
def test_page_region(page, region):
    """Test that a region is read from an RLCS page's own segment only."""
    assert page_region(page) == region


@pytest.mark.parametrize(
    ('page', 'lcq'),
    [
        (EU_LCQ, True),
        (f'{RLCS}/Club_Championship/2027/Kick-Off/Europe/Swiss_Group_B', True),
        (f'{RLCS}/Club_Championship/2027/Kick-Off', False),  # the LAN itself, not a regional Open
        (EU_OPEN, False),
        ('Other/Last_Chance_Qualifier/Europe', False),  # not an RLCS page
    ],
)
def test_is_lcq(page, lcq):
    """Test that only regional pages of the last-chance events count as last-chance qualifiers."""
    assert is_lcq(page) is lcq


def _played(page, first='a1 a2 a3', second='b1 b2 b3'):
    """A match on a page between two rosters."""
    return make_match(make_opponent('A', 3, first), make_opponent('B', 1, second), page=page)


def test_side_pool_from_the_players_latest_regional_match():
    """Test that a side takes the region most of its players last played in, and its last-chance status."""
    pools = Pools()
    pools.record(_played(EU_OPEN))
    pools.record(_played(NA_OPEN, first='a3 x1 x2'))
    pools.record(_played(WORLDS, first='a1 a2 a3'))  # international: changes nothing
    assert pools.side(frozenset({'a1', 'a2', 'a3'})) == SidePool('Europe', from_lcq=False)  # a3 moved to NA
    assert pools.side(frozenset({'a3', 'x1', 'x2'})) == SidePool('North_America', from_lcq=False)
    pools.record(_played(EU_LCQ, first='a1 a2 z1'))
    assert pools.side(frozenset({'a1', 'a2', 'a3'})) == SidePool('Europe', from_lcq=True)


def test_side_pool_without_a_majority():
    """Test that a split or unknown side has no region, and that one player alone is no majority."""
    pools = Pools()
    pools.record(_played(EU_LCQ, first='e1 e2 e3', second='n1 n2 n3'))
    pools.record(_played(NA_OPEN, first='n1 n2 n3'))
    assert pools.side(frozenset({'e1', 'n1', 'x'})) == SidePool(None, from_lcq=False)
    assert pools.side(frozenset({'e1', 'x', 'y'})) == SidePool(None, from_lcq=False)
    assert pools.side(frozenset()) == SidePool(None, from_lcq=False)
    assert pools.side(frozenset({'e1', 'x'})) == SidePool(None, from_lcq=False)  # half is no majority
    assert pools.side(frozenset({'e1', 'e2', 'n1'})) == SidePool('Europe', from_lcq=True)
