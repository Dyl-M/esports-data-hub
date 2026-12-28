"""Tests for edh.brackets.opens."""

# Third-party
import pytest

# Local
from edh.brackets.bracket import Source, from_lpdb, layout_seeds, results
from edh.brackets.opens import LOWER_PAIRS, STRAIGHT, UPPER_PAIRS, LeagueOpen, open_from_lpdb, simulate_open
from edh.brackets.simulate import placed, placements, play, with_results
from edh.exceptions import DataSourceError

from .conftest import gsl_groups, hybrid_brackets, league_opens, record, recorded_chance

GSL = gsl_groups()
GROUP_IDS = sorted(key.partition('/')[2] for key in GSL if key.startswith('Europe/'))  # the Kick-Off EU Open's
GROUPS = [match for bracket_id in GROUP_IDS for match in GSL[f'Europe/{bracket_id}']]
LAST = league_opens()
SPOTS = {'Europe': 4, 'Middle_East_and_North_Africa': 5, 'North_America': 6, 'Asia-Pacific': 7}


def _alphabetical(first, second, _match):
    """The team first in alphabetical order always wins."""
    return float(first < second)


def _even(*_):
    """Every series is a coin flip."""
    return 0.5


def _places(matches):
    """A played GSL group's places split by seed, from the winners Liquipedia records: {place: team}."""
    group = from_lpdb(matches)
    winners, losers = play(group, recorded_chance(matches), [0.5] * len(group))
    return {place: team for team, place in placed(placements(group), winners, losers, layout_seeds(group))}


def _named(stage, names, winner=''):
    """The last stage with teams named in some matches (`{'R02-M001': (first, second)}`), won by `winner` if given."""
    return [
        match.model_copy(
            update={
                'match2opponents': [
                    {'name': name, 'score': 4 * (str(side) == winner)}
                    for side, name in enumerate(names[match.match2id[-8:]], 1)
                ],
                'winner': winner,
                'finished': int(bool(winner)),
            }
        )
        if match.match2id[-8:] in names
        else match
        for match in stage
    ]


def _slots(match):
    """A match's slots, shortened: `A3`, `loser M001`..."""
    return [slot.value if slot.kind == 'seed' else f'{slot.kind} {slot.value[-4:]}' for slot in match.slots]


# === From LPDB ===


@pytest.mark.parametrize('region', ['Europe', 'North_America', 'South_America'])
def test_seeding_reproduces_the_kickoff_opens(region):
    """Test that the GSL places seed the played Kick-Off hybrids' first matches as the Open's pairings say."""
    group_a, group_b = (GSL[key] for key in sorted(GSL) if key.startswith(f'{region}/'))
    places = {f'A{place}': team for place, team in _places(group_a).items()}
    places |= {f'B{place}': team for place, team in _places(group_b).items()}
    named = {
        match.match2id[-8:]: [side['name'] for side in match.match2opponents] for match in hybrid_brackets()[region]
    }
    hybrid = {match_id: set(names) for match_id, names in named.items()}
    assert named['R02-M001'][0] == places['A1']  # group A holds the first team named in the first upper match
    expected = {
        'R01-M001': LOWER_PAIRS[0],
        'R01-M002': LOWER_PAIRS[1],
        'R02-M001': UPPER_PAIRS[0],
        'R02-M002': UPPER_PAIRS[1],
    }
    assert {match_id: hybrid[match_id] for match_id in expected} == {
        match_id: {places[first], places[second]} for match_id, (first, second) in expected.items()
    }


def test_hybrid_last_stage():
    """Test the EU shape: both groups seeded by place, upper losers into the quarterfinal of the same index."""
    league_open = open_from_lpdb([*GROUPS, *LAST['Europe']])
    assert [group[0].match_id for group in league_open.groups] == ['KUumUVuyjK_R01-M001', 'lOGI6gBRYQ_R01-M001']
    assert league_open.straight == ()
    assert [(match.match_id[-8:], match.lower, _slots(match)) for match in league_open.last_stage] == [
        ('R01-M001', False, ['A3', 'B4']),
        ('R01-M002', False, ['B3', 'A4']),
        ('R02-M001', False, ['A1', 'B2']),
        ('R02-M002', False, ['B1', 'A2']),
        ('R02-M003', True, ['loser M001', 'winner M001']),
        ('R02-M004', True, ['loser M002', 'winner M002']),
    ]


@pytest.mark.parametrize(
    ('first', 'second', 'group_a'),
    [
        (('BIG', 'Ikkaku'), ('Geekay Esports', 'Radosin Corp'), 1),  # BIG is in the second group by id
        (('Geekay Esports', 'Radosin Corp'), ('BIG', 'Ikkaku'), 0),
        (('', ''), ('BIG', 'Ikkaku'), 0),
    ],
)
def test_group_a_from_the_first_upper_match(first, second, group_a):
    """Test that group A holds the first team LPDB names in the first upper match, else the first group by id."""
    stage = _named(LAST['Europe'], {'R02-M001': first, 'R02-M002': second})
    assert open_from_lpdb([*GROUPS, *stage]).groups[0][0].match_id == f'{GROUP_IDS[group_a]}_R01-M001'


def test_played_last_stage_kept():
    """Test that a played upper match keeps its winner once its teams are where the pairings put them."""
    stage = _named(LAST['Europe'], {'R02-M001': ('BIG', 'Ikkaku')}, winner='2')  # LPDB's A: the second group by id
    recorded = recorded_chance(GROUPS)

    def chance(first, second, match):
        """The GSL groups' recorded winners, coin flips in the last stage."""
        return recorded(first, second, match) if match.match_id.rpartition('_')[0] in GROUP_IDS else 0.5

    chances = simulate_open(open_from_lpdb([*GROUPS, *stage]), with_results(chance, results(stage)), samples=20)
    assert chances['Ikkaku'] == 1.0
    assert chances['BIG'] < 1.0


def test_stage_order_checked():
    """Test that a last stage whose slots wait for a later match is an error."""
    league_open = open_from_lpdb([*GROUPS, *LAST['Europe']])
    reordered = LeagueOpen(league_open.groups, (), league_open.last_stage[::-1])
    with pytest.raises(DataSourceError, match=r'waits for'):
        simulate_open(reordered, _even, samples=1)


def test_hybrid_tiebreaker():
    """Test the MENA shape: the hybrid, then a tiebreaker between its quarterfinals' losers, played last."""
    stage = open_from_lpdb([*GROUPS, *LAST['Middle_East_and_North_Africa']]).last_stage
    assert [match.match_id for match in stage][-1] == 'KlkGvuqNFv_R01-M001'
    assert stage[-1].lower
    assert stage[-1].slots == (Source('loser', 'rMuTEcAmy4_R02-M003'), Source('loser', 'rMuTEcAmy4_R02-M004'))


@pytest.mark.parametrize(
    ('region', 'tiebreaker'), [('North_America', []), ('Asia-Pacific', [['loser M001', 'loser M002']])]
)
def test_qualification_matches(region, tiebreaker):
    """Test the NA and APAC shapes: places 1-2 straight, 3rd against the other group's 4th, then the losers' match."""
    league_open = open_from_lpdb([*GROUPS, *LAST[region]])
    assert league_open.straight == STRAIGHT
    assert [_slots(match) for match in league_open.last_stage] == [['A3', 'B4'], ['B3', 'A4'], *tiebreaker]
    assert [match.lower for match in league_open.last_stage] == [False, False, *(True for _ in tiebreaker)]


def test_open_needs_two_gsl_groups():
    """Test that a page without exactly two GSL groups is an error."""
    with pytest.raises(DataSourceError, match=r'2 GSL groups, found 1'):
        open_from_lpdb([*GSL['Europe/KUumUVuyjK'], *LAST['Europe']])


@pytest.mark.parametrize(
    ('stage', 'named'),
    [
        ([], 'none'),
        ([record(f'R01-M00{index}') for index in range(1, 5)], 'B'),
        ([*LAST['North_America'], *LAST['Asia-Pacific']], '6jhg63OLaJ, hua2h41UgY'),
        (LAST['Middle_East_and_North_Africa'][-1:], 'rMuTEcAmy4'),
    ],
)
def test_unknown_last_stage(stage, named):
    """Test that a last stage of no known shape is an error naming its brackets."""
    with pytest.raises(DataSourceError, match=rf'^Unknown Club League Open last stage: {named}$'):
        open_from_lpdb([*GROUPS, *stage])


def test_hybrid_shape():
    """Test that a 6-match bracket that isn't a hybrid's first rounds is an error."""
    stage = [record(f'R0{round_}-M00{index}') for round_ in (1, 2) for index in (1, 2, 3)]
    with pytest.raises(DataSourceError, match=r'Not the first rounds of a hybrid elimination: B_R01-M001, '):
        open_from_lpdb([*GROUPS, *stage])


def test_gsl_group_without_teams():
    """Test that GSL groups not seeded yet are an error."""
    unseeded = [
        match.model_copy(update={'match2opponents': [{'name': ''}, {'name': ''}]}) for match in GSL['Europe/lOGI6gBRYQ']
    ]
    with pytest.raises(DataSourceError, match=r'has a slot no team fills'):
        open_from_lpdb([*GSL['Europe/KUumUVuyjK'], *unseeded, *LAST['Europe']])


# === Simulation ===


@pytest.mark.parametrize(
    ('region', 'qualified'),
    [
        ('Europe', {'Detect Esports', 'BIG', 'Geekay Esports', 'CKA'}),
        ('Middle_East_and_North_Africa', {'Detect Esports', 'BIG', 'Geekay Esports', 'CKA', 'Frites Esports Club'}),
        (
            'North_America',
            {'Hey, its me, its joshyv.', 'CKA', 'BIG', 'Detect Esports', 'Geekay Esports', 'Frites Esports Club'},
        ),
        (
            'Asia-Pacific',
            {
                'Hey, its me, its joshyv.',
                'CKA',
                'BIG',
                'Detect Esports',
                'Geekay Esports',
                'Frites Esports Club',
                'Joseadores',
            },
        ),
    ],
)
def test_qualified_by_shape(region, qualified):
    """Test each shape's qualifiers when the team first in alphabetical order always wins, checked by hand.

    Group A's places: Hey 1, CKA 2, Geekay 3, Frites 4; group B's: BIG 1, Detect 2, Pirate Token 3, Joseadores 4.
    """
    chances = simulate_open(open_from_lpdb([*GROUPS, *LAST[region]]), _alphabetical, samples=3)
    assert {team for team, chance in chances.items() if chance} == qualified
    assert set(chances.values()) == {0.0, 1.0}
    assert len(chances) == 16


@pytest.mark.parametrize('region', SPOTS)
def test_spots_add_up(region):
    """Test that every sample hands out the region's spots, so the chances add up to them."""
    chances = simulate_open(open_from_lpdb([*GROUPS, *LAST[region]]), _even, samples=200, seed=1)
    assert sum(chances.values()) == pytest.approx(SPOTS[region])
    assert min(chances.values()) > 0


def test_simulate_open_is_seeded():
    """Test that the same seed gives the same chances, and another seed others."""
    league_open = open_from_lpdb([*GROUPS, *LAST['Europe']])
    first = simulate_open(league_open, _even, samples=100, seed=3)
    assert simulate_open(league_open, _even, samples=100, seed=3) == first
    assert simulate_open(league_open, _even, samples=100, seed=4) != first
    assert simulate_open(league_open, _even, samples=100) == simulate_open(league_open, _even, samples=100, seed=0)


def test_series_chance_asked_once_per_pair_and_match():
    """Test that each (teams, match) series chance is computed once over every sample."""
    asked = []

    def chance(first, second, match):
        """A coin flip, counting the questions."""
        asked.append((first, second, match))
        return 0.5

    simulate_open(open_from_lpdb([*GROUPS, *LAST['Europe']]), chance, samples=50)
    assert len(asked) == len(set(asked))
