"""Tests for edh/brackets/swiss.py - Swiss stages paired, ranked and played many times."""

# Standard library
import json

# Third-party
import numpy as np
import pytest

# Local
from edh.brackets.swiss import Score, SwissResult, pair_round, simulate_swiss, standings
from edh.exceptions import DataSourceError

from ..conftest import FIXTURES_DIR

PLAYED = json.loads((FIXTURES_DIR / 'lpdb' / 'rlcs_2027_kickoff_swiss.json').read_text(encoding='utf-8'))
GROUPS = list(PLAYED.values())  # EU and NA Kick-Off Opens group A: the groups that tell the Buchholz scores apart
SEEDS = [f'T{index:02}' for index in range(16)]
BO5_SCORES: list[Score] = [(3, 0), (3, 1), (3, 2), (2, 3), (1, 3), (0, 3)]


def _results(group, before=6):
    """The group's series played before a round."""
    return [
        SwissResult(first, second, (won, lost))
        for stage_round, _, first, second, won, lost in group['matches']
        if stage_round < before
    ]


def _won(*pairs):
    """Series won 3-0 by the first team of each pair."""
    return [SwissResult(first, second, (3, 0)) for first, second in pairs]


def _first_wins(*_):
    """The team listed first wins 3-0."""
    return {(3, 0): 1.0}


def _even(*_):
    """Every final score of a best of 5 is as likely."""
    return dict.fromkeys(BO5_SCORES, 1 / 6)


# === Pairings ===


@pytest.mark.parametrize('group', GROUPS, ids=['EU', 'NA'])
@pytest.mark.parametrize('stage_round', [1, 2, 3, 4, 5])
def test_pairings_replay_played_groups(group, stage_round):
    """Test that each round's series are the ones Liquipedia records, the better-ranked team first."""
    played = [(first, second) for number, _, first, second, *_ in group['matches'] if number == stage_round]
    assert sorted(pair_round(group['seeds'], _results(group, before=stage_round))) == sorted(played)


def test_round_one_by_seed():
    """Test that round 1 pits seed k against seed k + 8."""
    assert pair_round(SEEDS, []) == [(SEEDS[index], SEEDS[index + 8]) for index in range(8)]


def test_no_series_once_over():
    """Test that a finished stage has no next round."""
    assert pair_round(GROUPS[0]['seeds'], _results(GROUPS[0])) == []


def test_rematch_avoided():
    """Test that the first team of a pool skips the last one it already met and takes the one before."""
    results = _won(('T00', 'T03'), ('T03', 'T00'), ('T01', 'T02'), ('T02', 'T01'))  # T00 to T03 all 1-1
    assert pair_round(SEEDS, results)[:2] == [('T00', 'T02'), ('T01', 'T03')]


def test_rematch_when_unavoidable():
    """Test that a pool with no pairing free of rematches is paired as if none had been played."""
    pairs = pair_round(SEEDS, _won(('T00', 'T01'), ('T01', 'T00')))  # T00 and T01 alone at 1-1
    assert pairs == [('T00', 'T01'), *[(SEEDS[index], SEEDS[17 - index]) for index in range(2, 9)]]


def test_unavoidable_rematch_pairs_first_against_last():
    """Test the fallback on a pool of four sorted by Buchholz score: the first against the last, then inward.

    T00, T01, T02 and T03 are all 2-1, and T00 has met the three others. Buchholz scores: T00 3, T02 1, T01 and T03
    -1 (seed order), so the pool reads T00, T02, T01, T03.
    """
    results = _won(
        ('T00', 'T01'),
        ('T00', 'T03'),
        ('T02', 'T00'),
        ('T01', 'T04'),
        ('T01', 'T05'),
        ('T02', 'T06'),
        ('T07', 'T02'),
        ('T03', 'T08'),
        ('T03', 'T09'),
        ('T11', 'T10'),
    )
    assert pair_round(SEEDS, results)[:2] == [('T00', 'T03'), ('T02', 'T01')]


def test_series_need_a_winner():
    """Test that a tied series (one not played yet) is an error naming it, not a win."""
    with pytest.raises(DataSourceError, match=r'Swiss series T00 vs T08 has no winner \(0-0\)'):
        pair_round(SEEDS, [SwissResult('T00', 'T08', (0, 0))])


@pytest.mark.parametrize('seeds', [SEEDS[:15], [*SEEDS[:15], 'T00']], ids=['fifteen', 'duplicate'])
def test_sixteen_distinct_seeds(seeds):
    """Test that a stage without 16 distinct seeds is an error naming them."""
    with pytest.raises(DataSourceError, match=r'A Swiss stage needs 16 distinct seeds, got \d+: T00, T01'):
        pair_round(seeds, [])
    with pytest.raises(DataSourceError):
        standings(seeds, [])
    with pytest.raises(DataSourceError):
        simulate_swiss(seeds, _even, samples=1)


# === Standings ===


@pytest.mark.parametrize('group', GROUPS, ids=['EU', 'NA'])
def test_standings_replay_played_groups(group):
    """Test the final places Liquipedia gives: record, game difference, Buchholz score, then seed.

    On EU group A, Rotation Station is 6th ahead of TheCollector on Buchholz score (-1 against -2, same game
    difference), and SniR Esport 13th ahead of Reijin Corp on seed (same game difference and Buchholz score).
    """
    assert standings(group['seeds'], _results(group)) == group['standings']


# === Simulation ===


def test_first_team_always_wins():
    """Test the shares when the better-ranked team wins every series: every share 0 or 1, the top seed first."""
    shares = simulate_swiss(SEEDS, _first_wins, samples=3)
    assert shares.records['T00']['3-0'] == shares.places['T00']['1'] == 1.0
    assert shares.records['T15']['0-3'] == shares.places['T15']['16'] == 1.0
    assert {share for row in shares.places.values() for share in row.values()} == {0.0, 1.0}


def test_shares_add_up():
    """Test that each team's shares add up to one, each record's to its number of teams, each place's to one."""
    shares = simulate_swiss(SEEDS, _even, samples=300, seed=4)
    assert all(shares.records['T00'].values())  # each series its own draw: the top seed reaches every record
    assert all(sum(row.values()) == pytest.approx(1) for row in shares.records.values())
    assert all(sum(row.values()) == pytest.approx(1) for row in shares.places.values())
    totals = {label: sum(row[label] for row in shares.records.values()) for label in shares.records['T00']}
    assert totals == pytest.approx({'3-0': 2, '3-1': 3, '3-2': 3, '2-3': 3, '1-3': 3, '0-3': 2})
    assert list(totals) == ['3-0', '3-1', '3-2', '2-3', '1-3', '0-3']
    places = {label: sum(row[label] for row in shares.places.values()) for label in shares.places['T00']}
    assert places == pytest.approx(dict.fromkeys(map(str, range(1, 17)), 1))


def test_seed_repeats_the_draws():
    """Test that a seed gives the same shares every time, another seed other shares, and no seed seed 0's."""
    first = simulate_swiss(SEEDS, _even, samples=50, seed=7)
    assert simulate_swiss(SEEDS, _even, samples=50, seed=7) == first
    assert simulate_swiss(SEEDS, _even, samples=50, seed=8) != first
    assert simulate_swiss(SEEDS, _even, samples=50) == simulate_swiss(SEEDS, _even, samples=50, seed=0)


def test_draw_equal_to_a_bound_takes_the_next_score():
    """Test that a draw equal to a score's cumulative chance falls to the next score, so a 0 chance never comes out."""
    draw = float(np.random.default_rng(5).random((1, 33))[0, 0])  # the first series' draw (T00 against T08)

    def scores(first, *_):
        """T00 wins with chance equal to the first draw; elsewhere, the first team listed wins."""
        return {(3, 0): draw, (0, 3): 1 - draw} if first == 'T00' else {(3, 0): 1.0}

    assert simulate_swiss(SEEDS, scores, samples=1, seed=5).records['T00']['3-0'] == 0.0


def test_draws_above_every_bound_take_the_last_score():
    """Test that chances adding up to less than one give the draws above them to the last score."""
    shares = simulate_swiss(SEEDS, lambda *_: {(0, 3): 0.0, (3, 0): 0.0}, samples=2)
    assert shares.records['T00']['3-0'] == 1.0


def test_series_scores_asked_once_per_meeting():
    """Test that the scores are asked once per pair and round, with the round given from 1."""
    calls = []

    def scores(first, second, stage_round):
        """The first team listed wins; each question recorded."""
        calls.append((first, second, stage_round))
        return _first_wins()

    simulate_swiss(SEEDS, scores, samples=4)
    assert len(calls) == len(set(calls)) == 33
    assert ('T00', 'T08', 1) in calls
    assert {stage_round for *_, stage_round in calls} == {1, 2, 3, 4, 5}


def test_game_difference_counts():
    """Test that game difference decides places within a record: a 3-2 winner ranks below a 3-0 one."""

    def scores(first, *_):
        """T00 wins 3-2, every other first team 3-0."""
        return {(3, 2): 1.0} if first == 'T00' else {(3, 0): 1.0}

    shares = simulate_swiss(SEEDS, scores, samples=1)
    assert shares.records['T00']['3-0'] == 1.0
    assert shares.places['T00']['2'] == 1.0
