"""Tests for edh/brackets/simulate.py - double-elimination brackets played many times."""

# Third-party
import numpy as np
import pytest

# Local
from edh.brackets.bracket import Result, from_lpdb, hybrid_from_lpdb, layout_seeds
from edh.brackets.simulate import expected_places, placements, predicted_path, simulate, with_results
from edh.exceptions import DataSourceError

from .conftest import four_teams, gsl_groups, hybrid_brackets, six_teams

EU_GSL_A = from_lpdb(gsl_groups()['Europe/KUumUVuyjK'])

STRENGTH = {'A': 6, 'B': 5, 'C': 4, 'D': 3, 'E': 2, 'F': 1}


def _stronger(first, second, _match):
    """The stronger team always wins."""
    return 1.0 if STRENGTH[first] > STRENGTH[second] else 0.0


def _even(*_):
    """Every series is a coin flip."""
    return 0.5


def _short(labels):
    """Placements by where the team leaves: `(winner | loser, short match id)`."""
    return {(source.kind, source.value.removeprefix('B_')): label for source, label in labels.items()}


def _recorded(group):
    """A series chance where the winner Liquipedia records for a Kick-Off GSL group wins each series."""
    winners = {
        match.match2id: max(match.match2opponents, key=lambda side: side['score'])['name']
        for match in gsl_groups()[group]
    }

    def chance(first, _second, match):
        """1 if the first team listed won this match on Liquipedia, else 0."""
        return 1.0 if winners[match.match_id] == first else 0.0

    return chance


# === Placements ===


def test_placements_four_teams():
    """Test the final's winner 1st and loser 2nd, then the lower bracket's losers, the latest round best."""
    assert _short(placements(from_lpdb(four_teams()))) == {
        ('winner', 'R04-M001'): '1',
        ('loser', 'R04-M001'): '2',
        ('loser', 'R03-M001'): '3',
        ('loser', 'R02-M002'): '4',
    }


def test_placements_shared():
    """Test that the losers of the same round share a range of places."""
    assert _short(placements(from_lpdb(six_teams()))) == {
        ('winner', 'R05-M001'): '1',
        ('loser', 'R05-M001'): '2',
        ('loser', 'R04-M001'): '3',
        ('loser', 'R03-M002'): '4',
        ('loser', 'R02-M003'): '5-6',
        ('loser', 'R02-M004'): '5-6',
    }


def test_placements_qualifiers():
    """Test a GSL group: the upper qualifiers 1-2, the lower qualifiers 3-4, then the lower bracket's losers."""
    labels = {(source.kind, source.value.rpartition('_')[2]): label for source, label in placements(EU_GSL_A).items()}
    assert labels == {
        ('winner', 'R02-M001'): '1-2',
        ('winner', 'R02-M002'): '1-2',
        ('winner', 'R02-M003'): '3-4',
        ('winner', 'R02-M004'): '3-4',
        ('loser', 'R02-M003'): '5-6',
        ('loser', 'R02-M004'): '5-6',
        ('loser', 'R01-M005'): '7-8',
        ('loser', 'R01-M006'): '7-8',
    }


def test_placements_hybrid():
    """Test a hybrid bracket: the final's winner and loser, then the semifinal, quarterfinal and lower group losers."""
    labels = {
        (source.kind, source.value.rpartition('_')[2]): label
        for source, label in placements(hybrid_from_lpdb(hybrid_brackets()['Europe'])).items()
    }
    assert labels == {
        ('winner', 'R04-M001'): '1',
        ('loser', 'R04-M001'): '2',
        ('loser', 'R03-M001'): '3-4',
        ('loser', 'R03-M002'): '3-4',
        ('loser', 'R02-M003'): '5-6',
        ('loser', 'R02-M004'): '5-6',
        ('loser', 'R01-M001'): '7-8',
        ('loser', 'R01-M002'): '7-8',
    }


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


def test_gsl_places_split_by_seed():
    """Test the recorded EU GSL group A of the Kick-Off Opens, its shared places split by the layout's seeds.

    Seeds 1 to 8 are Geekay, Ikkaku, OGC, Frites, WLT, joshyv, TheCollector, CKA. Places 1 to 4 (Geekay, Ikkaku, WLT,
    joshyv) are the ones the Open Hybrid Elimination Bracket was seeded with (its Group A 1st to 4th).
    """
    shares = simulate(EU_GSL_A, _recorded('Europe/KUumUVuyjK'), samples=1, seed_order=layout_seeds(EU_GSL_A))
    assert list(shares['CKA']) == [str(place) for place in range(1, 9)]
    places = {label: team for team, row in shares.items() for label, share in row.items() if share}
    assert [places[str(place)] for place in range(1, 9)] == [
        'Geekay Esports',
        'Ikkaku',
        'WLT Gaming',
        'Hey, its me, its joshyv.',
        'TheCollector',
        'CKA',
        'OGC FC',
        'Frites Esports Club',
    ]


def test_gsl_places_shared_without_seeds():
    """Test that without a seed order, the GSL group's qualifiers share their places."""
    shares = simulate(EU_GSL_A, _recorded('Europe/KUumUVuyjK'), samples=1)
    assert list(shares['Geekay Esports']) == ['1-2', '3-4', '5-6', '7-8']
    assert shares['Geekay Esports']['1-2'] == shares['Ikkaku']['1-2'] == 1.0


def test_simulate_keeps_played_results():
    """Test that played matches keep their winner in every sample: D's upset of A sends A to the lower bracket.

    B beats D in the upper final; A beats C, then D, in the lower bracket, then B in the final.
    """
    shares = simulate(from_lpdb(four_teams()), with_results(_stronger, {'B_R01-M001': Result('D', ('1', '3'))}), 50)
    assert [max(shares[team], key=shares[team].__getitem__) for team in 'ABCD'] == ['1', '2', '4', '3']
    assert shares['A']['1'] == 1.0


# === Played results ===


def test_with_results():
    """Test that a played match's winner wins with certainty, whatever the order, and others ask the given chance."""
    bracket = from_lpdb(four_teams())
    chance = with_results(_even, {'B_R01-M001': Result('D', ('1', '3'))})
    assert chance('A', 'D', bracket[0]) == 0.0
    assert chance('D', 'A', bracket[0]) == 1.0
    assert chance('B', 'C', bracket[1]) == 0.5


def test_with_results_winner_elsewhere():
    """Test that a played match whose winner the bracket doesn't put there is an error naming the teams."""
    chance = with_results(_even, {'B_R01-M001': Result('E', ('3', '0'))})
    with pytest.raises(DataSourceError, match='E won B_R01-M001, but the bracket puts A and D there'):
        chance('A', 'D', from_lpdb(four_teams())[0])


# === Predicted path ===


def test_predicted_path_favorites_win():
    """Test that every favorite advances, losers dropping where the bracket sends them."""
    path = predicted_path(from_lpdb(four_teams()), _stronger)
    assert [
        (meeting.match.match_id, meeting.first, meeting.second, meeting.winner, meeting.loser) for meeting in path
    ] == [
        ('B_R01-M001', 'A', 'D', 'A', 'D'),
        ('B_R01-M002', 'B', 'C', 'B', 'C'),
        ('B_R02-M001', 'A', 'B', 'A', 'B'),
        ('B_R02-M002', 'D', 'C', 'C', 'D'),
        ('B_R03-M001', 'B', 'C', 'B', 'C'),
        ('B_R04-M001', 'A', 'B', 'A', 'B'),
    ]
    assert [meeting.chance for meeting in path] == [1.0, 1.0, 1.0, 0.0, 1.0, 1.0]


def test_predicted_path_even_chance_advances_the_first_team():
    """Test that an even series sends the first team listed through."""
    path = predicted_path(from_lpdb(four_teams()), _even)
    assert (path[0].winner, path[0].loser) == ('A', 'D')


def test_predicted_path_follows_played_results():
    """Test that the path starts from the played results: D's upset puts it in the upper final."""
    path = predicted_path(from_lpdb(four_teams()), with_results(_stronger, {'B_R01-M001': Result('D', ('1', '3'))}))
    assert (path[2].first, path[2].second, path[2].winner) == ('D', 'B', 'B')


def test_predicted_path_checks_the_order():
    """Test that a match waiting for a later one is an error, as for the simulation."""
    with pytest.raises(DataSourceError, match='Match B_R04-M001 waits for'):
        predicted_path(list(reversed(from_lpdb(four_teams()))), _even)


def test_expected_places():
    """Test that a shared range counts as its middle."""
    shares = {'A': {'1': 0.5, '2': 0.5, '3-4': 0.0}, 'B': {'1': 0.0, '2': 0.25, '3-4': 0.75}}
    assert expected_places(shares) == {'A': 1.5, 'B': 0.25 * 2 + 0.75 * 3.5}


def test_seed_order_must_be_the_teams():
    """Test that a seed order other than the bracket's teams is an error naming both."""
    with pytest.raises(DataSourceError, match=r'The seed order \(A, B\) is not the bracket teams \(A, D, B, C\)'):
        simulate(from_lpdb(four_teams()), _even, samples=1, seed_order=['A', 'B'])
