"""Tests for edh/brackets/bracket.py - double-elimination brackets built from LPDB's bracket data."""

# Standard library
import datetime as dt

# Third-party
import pytest
from liquipydia import LiquipediaError, Match

# Local
from edh.brackets.bracket import (
    BracketMatch,
    Result,
    Source,
    fetch_bracket,
    from_lpdb,
    hybrid_from_lpdb,
    layout_seeds,
    results,
    round_of,
    teams,
)
from edh.exceptions import DataSourceError

from ..predictions.conftest import FakeClient
from .conftest import four_teams, gsl_groups, hybrid_brackets, record, replay, six_teams

GSL = gsl_groups()
HYBRID = hybrid_brackets()


def _slots(bracket):
    """Each match's slots as short `(kind, value)` pairs, by short match id."""
    short = {match.match_id: match.match_id.removeprefix('B_') for match in bracket}
    return {
        short[match.match_id]: [(slot.kind, short.get(slot.value, slot.value)) for slot in match.slots]
        for match in bracket
    }


# === Building ===


def test_four_teams():
    """Test seeds, winners' links, the losers of one upper round facing each other, and the upper final's drop."""
    bracket = from_lpdb(reversed(four_teams()))  # any order in, id order out
    assert _slots(bracket) == {
        'R01-M001': [('seed', 'A'), ('seed', 'D')],
        'R01-M002': [('seed', 'B'), ('seed', 'C')],
        'R02-M001': [('winner', 'R01-M001'), ('winner', 'R01-M002')],
        'R02-M002': [('loser', 'R01-M001'), ('loser', 'R01-M002')],
        'R03-M001': [('loser', 'R02-M001'), ('winner', 'R02-M002')],
        'R04-M001': [('winner', 'R02-M001'), ('winner', 'R03-M001')],
    }
    assert [match.lower for match in bracket] == [False, False, False, True, True, False]


def test_six_teams_cross_two_upper_rounds():
    """Test the Kick-Off's drops: the later upper round's k-th loser against the earlier round's k-th from the end."""
    slots = _slots(from_lpdb(six_teams()))
    assert slots['R02-M001'] == [('seed', 'A'), ('winner', 'R01-M001')]
    assert slots['R02-M003'] == [('loser', 'R02-M001'), ('loser', 'R01-M002')]
    assert slots['R02-M004'] == [('loser', 'R02-M002'), ('loser', 'R01-M001')]
    assert slots['R04-M001'] == [('loser', 'R03-M001'), ('winner', 'R03-M002')]


def test_eight_teams_one_upper_round_side_by_side():
    """Test that an upper round of twice as many matches pairs its losers side by side, and the next round reversed."""
    seeds = [record(f'R01-M00{n}', upper=f'R02-M00{(n + 1) // 2}', names=(f'T{n}', f'U{n}')) for n in range(1, 5)]
    records = [
        *seeds,
        record('R02-M001', upper='R03-M001', feeders=('R01-M001', 'R01-M002')),
        record('R02-M002', upper='R03-M001', feeders=('R01-M003', 'R01-M004')),
        record('R02-M003', 'lower', upper='R03-M002'),
        record('R02-M004', 'lower', upper='R03-M003'),
        record('R03-M001', upper='R06-M001', feeders=('R02-M001', 'R02-M002')),
        record('R03-M002', 'lower', upper='R04-M001', feeders=(None, 'R02-M003')),
        record('R03-M003', 'lower', upper='R04-M001', feeders=(None, 'R02-M004')),
        record('R04-M001', 'lower', upper='R05-M001', feeders=('R03-M002', 'R03-M003')),
        record('R05-M001', 'lower', upper='R06-M001', feeders=(None, 'R04-M001')),
        record('R06-M001', feeders=('R03-M001', 'R05-M001')),
    ]
    slots = _slots(from_lpdb(records))
    assert slots['R02-M003'] == [('loser', 'R01-M001'), ('loser', 'R01-M002')]
    assert slots['R02-M004'] == [('loser', 'R01-M003'), ('loser', 'R01-M004')]
    assert slots['R03-M002'] == [('loser', 'R02-M002'), ('winner', 'R02-M003')]
    assert slots['R03-M003'] == [('loser', 'R02-M001'), ('winner', 'R02-M004')]
    assert slots['R05-M001'] == [('loser', 'R03-M001'), ('winner', 'R04-M001')]


def test_played_lower_bracket_names_are_not_seeds():
    """Test that the teams LPDB names in a played lower bracket are read as the losers who dropped there."""
    records = four_teams()
    records[3] = record('R02-M002', 'lower', upper='R03-M001', names=('D', 'C'))
    records[4] = record('R03-M001', 'lower', upper='R04-M001', feeders=(None, 'R02-M002'), names=('B', 'D'))
    assert _slots(from_lpdb(records)) == _slots(from_lpdb(four_teams()))


@pytest.mark.parametrize('group', GSL.values(), ids=GSL)
def test_gsl_groups_replay(group):
    """Test that the played Kick-Off GSL groups' pairings follow from the bracket and their recorded winners.

    Losers of upper round 1 meet side by side; losers of upper round 2 (whose winners qualify, going nowhere) drop into
    lower round 2 in reverse order.
    """
    played, recorded = replay(from_lpdb(group), group)
    assert played == recorded


def test_losers_of_a_round_going_on_must_drop():
    """Test that only a last upper round whose winners go nowhere may keep its losers (a final, or qualifiers)."""
    with pytest.raises(DataSourceError, match=r'No lower bracket slot for the losers of B_R02-M001'):
        from_lpdb(four_teams()[:4])


@pytest.mark.parametrize('bracket', HYBRID.values(), ids=HYBRID)
def test_hybrid_brackets_replay(bracket):
    """Test that the played Kick-Off hybrid brackets' pairings follow from the rulebook and their recorded winners.

    Upper group match k's loser joins quarterfinal k, its winner the other quarterfinal's semifinal (LPDB links
    neither); the lower group's seeds sit in the lower bracket.
    """
    played, recorded = replay(hybrid_from_lpdb(bracket), bracket)
    assert played == recorded


def test_hybrid_slots():
    """Test the hybrid bracket's sources: seeded groups, straight drops into the quarterfinals, crossed semifinals."""
    slots = {
        match.match_id.rpartition('_')[2]: [(slot.kind, slot.value.rpartition('_')[2]) for slot in match.slots]
        for match in hybrid_from_lpdb(reversed(HYBRID['Europe']))
    }
    assert slots == {
        'R01-M001': [('seed', 'Rotation Station'), ('seed', 'WLT Gaming')],
        'R01-M002': [('seed', 'Hey, its me, its joshyv.'), ('seed', 'Pirate Token')],
        'R02-M001': [('seed', 'Geekay Esports'), ('seed', 'Radosin Corp')],
        'R02-M002': [('seed', 'BIG'), ('seed', 'Ikkaku')],
        'R02-M003': [('loser', 'R02-M001'), ('winner', 'R01-M001')],
        'R02-M004': [('loser', 'R02-M002'), ('winner', 'R01-M002')],
        'R03-M001': [('winner', 'R02-M002'), ('winner', 'R02-M003')],
        'R03-M002': [('winner', 'R02-M001'), ('winner', 'R02-M004')],
        'R04-M001': [('winner', 'R03-M001'), ('winner', 'R03-M002')],
    }


@pytest.mark.parametrize(
    'records',
    [HYBRID['Europe'][:-1], [*HYBRID['Europe'], record('R05-M001')], GSL['Europe/KUumUVuyjK'][:9]],
    ids=['no final', 'one match too many', 'GSL group'],
)
def test_hybrid_shape(records):
    """Test that matches not shaped as a hybrid bracket are an error listing them."""
    with pytest.raises(DataSourceError, match=r'Not a hybrid elimination bracket: '):
        hybrid_from_lpdb(records)


def test_hybrid_group_without_team():
    """Test that a group match with a slot no team fills is an error naming the match."""
    records = list(HYBRID['Europe'])
    records[0] = records[0].model_copy(update={'match2opponents': [{'name': 'Rotation Station'}]})
    with pytest.raises(DataSourceError, match=r'Match Hwenmue5CH_R01-M001 has a slot no team fills'):
        hybrid_from_lpdb(records)


def test_slot_without_team():
    """Test that an upper match slot with no seed and no feeder is an error naming the match."""
    records = four_teams()
    records[0] = record('R01-M001', upper='R02-M001', names=('A', ''))
    with pytest.raises(DataSourceError, match=r'Match B_R01-M001 has a slot no team fills'):
        from_lpdb(records)


def test_drop_without_upper_round():
    """Test that open lower slots no upper round fits are an error naming the matches."""
    records = [*four_teams(), record('R03-M002', 'lower', upper='R04-M001')]
    with pytest.raises(DataSourceError, match=r'No upper round of 2 matches drops into B_R03-M001, B_R03-M002'):
        from_lpdb(records)


def test_losers_without_lower_slot():
    """Test that upper losers with nowhere to drop are an error naming their round."""
    records = [rec for rec in four_teams() if rec.match2id not in {'B_R02-M002', 'B_R03-M001'}]
    with pytest.raises(DataSourceError, match=r'No lower bracket slot for the losers of B_R01-M001, B_R01-M002'):
        from_lpdb(records)


# === Helpers ===


def test_round_of():
    """Test that a match's round is read from its LPDB id."""
    assert round_of('VBdiLM7C0o_R02-M009') == 'R02'


def test_layout_seeds():
    """Test that a GSL group's seeds are read from round 1's layout: 1-8, 4-5, 2-7, 3-6 (EU group A of the Kick-Off).

    The seeds match the rulebook's GSL seeding from the Swiss places (Swiss A 1st, B 2nd, A 3rd...), checked by hand.
    """
    assert layout_seeds(from_lpdb(GSL['Europe/KUumUVuyjK'])) == [
        'Geekay Esports',
        'Ikkaku',
        'OGC FC',
        'Frites Esports Club',
        'WLT Gaming',
        'Hey, its me, its joshyv.',
        'TheCollector',
        'CKA',
    ]
    assert layout_seeds(from_lpdb(four_teams())) == ['A', 'B', 'C', 'D']


def test_layout_seeds_need_a_power_of_two():
    """Test that seeds filling no bracket layout (six, two of them waiting in round 2) are an error."""
    with pytest.raises(DataSourceError, match=r'6 seeded teams fit no bracket layout by seed'):
        layout_seeds(from_lpdb(six_teams()))


def test_teams():
    """Test that the seeded teams are listed in match order."""
    match = BracketMatch('B_R01', lower=False, slots=(Source('seed', 'A'), Source('winner', 'B_R00')))
    assert list(teams([match, *from_lpdb(four_teams())])) == ['A', 'A', 'D', 'B', 'C']


# === Results ===


def _match(match_id, opponents, **fields):
    """An LPDB match with its opponents and result fields (`winner`, `finished`, `date`)."""
    return Match.model_validate({'match2id': match_id, 'match2opponents': opponents, **fields})


def test_results():
    """Test that finished matches with a winner give their winner, both scores and their day; walkovers their status."""
    played = results(
        [
            _match(
                'B_R01',
                [{'name': 'A', 'score': 1}, {'name': 'B', 'score': 3}],
                winner='2',
                finished=1,
                date='2026-12-09 15:00:00',
            ),
            _match(
                'B_R02',
                [{'name': 'C', 'score': -1, 'status': 'W'}, {'name': 'D', 'score': -1, 'status': 'FF'}],
                winner='1',
                finished=1,
            ),
        ]
    )
    assert played == {
        'B_R01': Result(('A', 'B'), 'B', ('1', '3'), dt.date(2026, 12, 9)),
        'B_R02': Result(('C', 'D'), 'C', ('W', 'FF')),
    }


@pytest.mark.parametrize(
    ('opponents', 'fields'),
    [
        ([{'name': 'A', 'score': 2}, {'name': 'B', 'score': 1}], {'winner': '1', 'finished': 0}),  # in progress
        ([{'name': 'A', 'score': 0}, {'name': 'B', 'score': 0}], {'winner': '', 'finished': 1}),  # no winner
        ([{'name': 'A', 'score': 0}, {'name': 'B', 'score': 0}], {'winner': '0', 'finished': 1}),  # a draw
        ([{'name': 'A', 'score': 3}, {'name': '', 'score': 0}], {'winner': '1', 'finished': 1}),  # a team unknown
        ([{'name': 'A', 'score': 3}], {'winner': '1', 'finished': 1}),  # one opponent
    ],
)
def test_results_skip_unplayed(opponents, fields):
    """Test that unfinished matches, matches without a winner and matches missing a team are not results."""
    assert results([_match('B_R01', opponents, **fields)]) == {}


# === LPDB ===


def test_fetch_bracket():
    """Test that a page's matches are read with their bracket data, 1000 per request, as liquipydia models."""
    client = FakeClient([{'match2id': 'B_R01-M001', 'match2opponents': [], 'match2bracketdata': {}}])
    matches = fetch_bracket(client, 'rocketleague', 'Some/Event')
    assert [match.match2id for match in matches] == ['B_R01-M001']
    assert client.matches.queries == [
        {
            'wiki': 'rocketleague',
            'conditions': '[[pagename::Some/Event]]',
            'query': 'match2id, match2opponents, match2bracketdata, winner, finished, date',
            'order': None,
            'size': 1000,
        }
    ]


def test_fetch_bracket_error():
    """Test that an LPDB failure is a DataSourceError naming the page and the cause."""
    client = FakeClient(error=LiquipediaError('rate limited'))
    with pytest.raises(DataSourceError, match=r'LPDB matches of Some/Event unavailable \(rate limited\)'):
        fetch_bracket(client, 'rocketleague', 'Some/Event')
