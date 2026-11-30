"""Tests for edh/brackets/simulate.py - double-elimination brackets played many times."""

# Third-party
import numpy as np
import pytest

# Local
from edh.brackets.bracket import from_lpdb
from edh.brackets.simulate import placements, simulate
from edh.exceptions import DataSourceError

from .conftest import four_teams, six_teams

STRENGTH = {'A': 6, 'B': 5, 'C': 4, 'D': 3, 'E': 2, 'F': 1}


def _stronger(first, second, _match):
    """The stronger team always wins."""
    return 1.0 if STRENGTH[first] > STRENGTH[second] else 0.0


def _even(*_):
    """Every series is a coin flip."""
    return 0.5


def _short(labels):
    """Placements by short match id."""
    return {match_id.removeprefix('B_'): label for match_id, label in labels.items()}


# === Placements ===


def test_placements_four_teams():
    """Test the final's loser 2nd, then the lower bracket's losers, the latest round best."""
    assert _short(placements(from_lpdb(four_teams()))) == {'R04-M001': '2', 'R03-M001': '3', 'R02-M002': '4'}


def test_placements_shared():
    """Test that the losers of the same round share a range of places."""
    assert _short(placements(from_lpdb(six_teams()))) == {
        'R05-M001': '2',
        'R04-M001': '3',
        'R03-M002': '4',
        'R02-M003': '5-6',
        'R02-M004': '5-6',
    }


def test_placements_need_one_final():
    """Test that a bracket whose winners go nowhere twice is an error naming the matches."""
    bracket = [match for match in from_lpdb(four_teams()) if match.match_id != 'B_R04-M001']
    with pytest.raises(DataSourceError, match=r'A bracket needs one final, found 2: B_R02-M001, B_R03-M001'):
        placements(bracket)


# === Simulation ===


def test_stronger_team_always_wins():
    """Test the placements when the stronger team wins every series: the strength order, every share 0 or 1."""
    shares = simulate(from_lpdb(four_teams()), _stronger, samples=5)
    assert shares == {
        'A': {'1': 1.0, '2': 0.0, '3': 0.0, '4': 0.0},
        'D': {'1': 0.0, '2': 0.0, '3': 0.0, '4': 1.0},
        'B': {'1': 0.0, '2': 1.0, '3': 0.0, '4': 0.0},
        'C': {'1': 0.0, '2': 0.0, '3': 1.0, '4': 0.0},
    }


def test_shares_add_up():
    """Test that each team's shares add up to one, and each placement's to its number of places."""
    shares = simulate(from_lpdb(six_teams()), _even, samples=400, seed=3)
    assert all(sum(row.values()) == pytest.approx(1) for row in shares.values())
    totals = {label: sum(row[label] for row in shares.values()) for label in shares['A']}
    assert totals == pytest.approx({'1': 1, '2': 1, '3': 1, '4': 1, '5-6': 2})


def test_seed_repeats_the_draws():
    """Test that a seed gives the same shares every time, and another seed other shares."""
    bracket = from_lpdb(six_teams())
    first = simulate(bracket, _even, samples=200, seed=7)
    assert simulate(bracket, _even, samples=200, seed=7) == first
    assert simulate(bracket, _even, samples=200, seed=8) != first


def test_default_seed():
    """Test that without a seed, the draws are seed 0's."""
    bracket = from_lpdb(six_teams())
    assert simulate(bracket, _even, samples=200) == simulate(bracket, _even, samples=200, seed=0)


def test_draw_equal_to_the_chance_loses():
    """Test that a series whose chance equals its draw is lost, so that a 0 chance can never win."""
    bracket = from_lpdb(four_teams())
    draw = float(np.random.default_rng(5).random((1, len(bracket)))[0, 0])  # the first match's draw (A against D)

    def chance(_first, _second, match):
        """The first match's draw as its chance; elsewhere, the first team listed wins."""
        return draw if match.match_id == 'B_R01-M001' else 1.0

    # D beats A, then B (upper final) and B again in the final; A beats C in the lower bracket, then loses to B
    assert simulate(bracket, chance, samples=1, seed=5)['D']['1'] == 1.0


def test_series_chance_asked_once_per_meeting():
    """Test that the series chance is asked once per pair and match, with the match given."""
    calls = []

    def chance(first, second, match):
        """The stronger team wins; each question recorded."""
        calls.append((first, second, match.match_id))
        return _stronger(first, second, match)

    simulate(from_lpdb(four_teams()), chance, samples=10)
    assert len(calls) == len(set(calls)) == 6
    assert ('A', 'D', 'B_R01-M001') in calls


def test_slots_must_wait_for_played_matches():
    """Test that a match waiting for a match played after it is an error naming both."""
    with pytest.raises(DataSourceError, match=r'Match B_R04-M001 waits for B_R02-M001, B_R03-M001'):
        simulate(list(reversed(from_lpdb(four_teams()))), _even, samples=1)
