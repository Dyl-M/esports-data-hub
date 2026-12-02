"""Tests for edh/predictions/evaluation.py - walk-forward evaluation and scores."""

# Standard library
import datetime as dt
import math
from dataclasses import astuple, replace

# Third-party
import pytest

# Local
from edh.predictions.evaluation import (
    CalibrationBin,
    Prediction,
    breakdown,
    calibration,
    favorite_calibration,
    first_team_share,
    score,
    walk_forward,
)
from edh.predictions.lineups import identify_lineups
from edh.predictions.ratings import NO_REGIONS, Elo, Uniform

from .conftest import make_match, make_opponent

START = dt.datetime(2025, 5, 1, 18, tzinfo=dt.UTC)  # RLCS 2025


class _Spy(Uniform):
    """A uniform model recording every call, in order."""

    def __init__(self):
        self.calls = []
        self.continuities = []
        self.regions = []
        self.qualifiers = []

    def introduce(self, member, predecessor):
        """Record a new member and its predecessor."""
        self.calls.append(('introduce', member, predecessor))

    def new_season(self, member, continuity):
        """Record a member's new season."""
        self.calls.append(('new_season', member))
        self.continuities.append(continuity)

    def game_probability(self, first, second, regions=NO_REGIONS):
        """Record a prediction, a coin flip."""
        self.calls.append(('predict', first, second))
        self.regions.append(regions)
        return 0.5

    def update(self, first, second, games, context):
        """Record what was learned."""
        self.calls.append(('update', first, second, games))
        self.qualifiers.append(context.qualifier)


def _match(day, first, second, games=(3, 1), **kwargs):
    """A match on day (from START) between two (name, players) sides."""
    (first_name, first_players), (second_name, second_players) = first, second
    opponents = (
        make_opponent(first_name, games[0], first_players),
        make_opponent(second_name, games[1], second_players),
    )
    return make_match(*opponents, match_id=f'm{day:03d}', played_at=START + dt.timedelta(days=day), **kwargs)


def _walk(matches, identity='name', model=None):
    """Run the walk-forward with a model (a spy by default); return the model and the predictions."""
    model = model or _Spy()
    return model, walk_forward(matches, identify_lineups(matches), identity, model)


A, B, C = ('A', 'a1 a2 a3'), ('B', 'b1 b2 b3'), ('C', 'c1 c2 c3')

# === Walk-forward ===


def test_each_match_predicted_before_it_is_learned():
    """Test that the members are introduced, then the match predicted, then learned from."""
    model, predictions = _walk([_match(0, A, B)])
    assert model.calls == [
        ('introduce', 'A', None),
        ('introduce', 'B', None),
        ('predict', ('A',), ('B',)),
        ('update', ('A',), ('B',), (3, 1)),
    ]
    assert predictions == [Prediction('m000', 2025, '1', False, 0.5, 0.5, (3, 1))]


def test_walkovers_are_neither_predicted_nor_learned():
    """Test that a walkover adds its teams but no prediction or update."""
    walkover = replace(make_match(make_opponent('A', 1), make_opponent('B', 0), played_at=START), walkover=True)
    model, predictions = _walk([walkover])
    assert [call[0] for call in model.calls] == ['introduce', 'introduce']
    assert predictions == []


@pytest.mark.parametrize(
    ('identity', 'members'),
    [('name', ('A',)), ('lineup', ('0',)), ('players', ('a1', 'a2', 'a3'))],
)
def test_members_per_identity(identity, members):
    """Test that a side is rated as its name, its lineup id, or its players."""
    model, _ = _walk([_match(0, A, B)], identity)
    assert model.calls[-2][1] == members


def test_players_without_roster():
    """Test that a side without roster uses its lineup's latest roster, or its name when it never had one."""
    matches = [_match(0, A, B), _match(1, ('A', ''), ('D', ''))]
    model, _ = _walk(matches, 'players')
    assert model.calls[-2][1:] == (('a1', 'a2', 'a3'), ('D',))


def test_lineups_inherit_and_seasons_start():
    """Test that a renamed lineup is introduced from its predecessor and a new season is announced once per member."""
    matches = [_match(0, A, B), _match(140, ('A', 'a1 a2 a3'), B), _match(150, ('Rebrand', 'a1 a2 x'), B)]
    model, _ = _walk(matches, 'lineup')
    assert ('new_season', '0') in model.calls  # May 2025, then September 2025 (RLCS 2026)
    assert ('new_season', '1') in model.calls
    assert ('introduce', '2', '0') in model.calls
    assert ('new_season', '2') not in model.calls  # its predecessor already played this season


def test_heir_of_an_earlier_season_starts_the_new_season():
    """Test that a lineup inheriting from one last seen in an earlier season is pulled toward the mean like it."""
    matches = [_match(0, A, B), _match(110, A, B), _match(140, ('Rebrand', 'a1 a2 x'), B)]  # A in 2025, Rebrand in 2026
    model, _ = _walk(matches, 'lineup')
    start = model.calls.index(('introduce', '2', '0'))
    calls = model.calls[start:]
    assert calls[:2] == [('introduce', '2', '0'), ('new_season', '2')]


def test_new_season_continuity_of_the_roster():
    """Test that a new season is told the share of the roster kept since the member's latest match."""
    matches = [_match(0, A, B), _match(140, ('A', 'a1 a2 x'), B), _match(141, ('D', ''), B)]
    model, _ = _walk(matches, 'lineup')
    assert model.continuities == [2 / 3, 1.0]  # A kept a1 and a2, B its whole roster; D has no roster at all


def test_new_season_continuity_without_a_roster():
    """Test that a roster missing now or at the member's latest match gives no continuity."""
    model, _ = _walk([_match(0, A, ('E', '')), _match(140, ('A', ''), ('E', 'e1 e2 e3'))])
    assert model.continuities == [0.0, 0.0]


RLCS = 'Rocket_League_Championship_Series/2026'


def test_regions_of_the_sides():
    """Test that each side's region is passed to the model and marks cross-region and last-chance predictions."""
    matches = [
        _match(0, A, B, page=f'{RLCS}/Europe/Open_1'),
        _match(1, C, ('D', 'd1 d2 d3'), page=f'{RLCS}/Last_Chance_Qualifier/North_America'),
        _match(2, A, C, page=RLCS),
        _match(3, A, B, page=RLCS),
    ]
    model, predictions = _walk(matches)
    assert model.regions == [(None, None), (None, None), ('Europe', 'North_America'), ('Europe', 'Europe')]
    assert [(p.cross_region, p.from_lcq) for p in predictions] == [(False, False)] * 2 + [(True, True), (False, False)]


def test_qualifiers_marked_by_tier_type():
    """Test that a series of a qualifier (Liquipedia tier type) is learned as one."""
    model, _ = _walk([_match(0, A, B), replace(_match(1, A, B), tier_type='Qualifier')])
    assert model.qualifiers == [False, True]


def test_series_probability_uses_the_winning_score():
    """Test that the series probability is computed for the series' length (the winner's score)."""
    _, predictions = _walk([_match(0, A, B, (4, 2)), _match(1, A, B, (2, 0))], model=Elo(k=100))
    assert len(predictions) == 2
    first, second = predictions[0], predictions[1]
    assert first.series_probability == 0.5
    assert second.series_probability == pytest.approx(second.game_probability**2 * (3 - 2 * second.game_probability))


def test_experience_counts_matches_before():
    """Test that a match is experienced once both lineups have played `EXPERIENCED_MATCHES` matches."""
    matches = [_match(day, A, B) for day in range(11)]
    _, predictions = _walk(matches)
    assert [prediction.experienced for prediction in predictions] == [False] * 10 + [True]


# === Scores ===


def _prediction(p, games=(3, 1), **kwargs):
    """A prediction with game probability p (the series probability too, unless given)."""
    fields = {'match_id': 'm', 'season': 2026, 'tier': '1', 'experienced': True, 'game_probability': p}
    return Prediction(**({**fields, 'series_probability': p, 'games': games} | kwargs))


def test_uniform_scores():
    """Test that coin flips score ln 2 per series and per game, a Brier score of 1/4 and half the series right."""
    scores = score([_prediction(0.5), _prediction(0.5, (1, 3))])
    assert (scores.matches, scores.brier, scores.accuracy) == (2, 0.25, 0.5)
    assert scores.log_loss == pytest.approx(math.log(2))
    assert scores.game_log_loss == pytest.approx(math.log(2))


def test_scores_reward_confident_right_predictions():
    """Test the scores of one right and one wrong prediction, certainty clipped so log losses stay finite."""
    scores = score([_prediction(0.8, (3, 0)), _prediction(1.0, (0, 3))])
    assert scores.accuracy == 0.5
    assert scores.brier == pytest.approx((0.2**2 + 1) / 2)
    assert scores.log_loss == pytest.approx((-math.log(0.8) - math.log(1e-6)) / 2)
    assert scores.game_log_loss == pytest.approx((-3 * math.log(0.8) - 3 * math.log(1e-6)) / 6)


@pytest.mark.parametrize(
    ('p', 'games', 'correct'), [(0.6, (3, 1), 1.0), (0.6, (1, 3), 0.0), (0.4, (1, 3), 1.0), (0.5, (1, 3), 0.5)]
)
def test_accuracy_counts_favorites(p, games, correct):
    """Test that a series counts as right when its winner was the favorite, half when it was a coin flip."""
    assert score([_prediction(p, games)]).accuracy == correct


def test_score_needs_predictions():
    """Test that scoring nothing is an error."""
    with pytest.raises(ValueError, match='no prediction'):
        score([])


def test_calibration_bins():
    """Test that predictions are grouped by predicted probability, the last bin including 1."""
    predictions = [_prediction(0.05, (0, 3)), _prediction(0.15, (3, 0)), _prediction(0.95), _prediction(1.0)]
    bins = calibration(predictions, bins=10)
    assert [(row.low, row.matches) for row in bins] == [(0.0, 1), (0.1, 1), (0.9, 2)]
    assert (bins[2].predicted, bins[2].observed) == (pytest.approx(0.975), 1.0)


def test_favorite_calibration_mirrors_and_merges():
    """Test that bins of the second team's favorites are mirrored, then merged with the bin they land on by series."""
    bins = [
        CalibrationBin(0.1, 0.2, 10, 0.15, 0.2),  # mirrored onto 0.8-0.9: favorites at 0.85, 80% won
        CalibrationBin(0.4, 0.5, 20, 0.45, 0.6),  # ends at one half: mirrored onto 0.5-0.6
        CalibrationBin(0.5, 0.6, 5, 0.55, 0.8),  # starts at one half: kept
        CalibrationBin(0.8, 0.9, 30, 0.85, 0.9),
    ]
    assert _rounded(favorite_calibration(bins)) == [
        (0.5, 0.6, 25, 0.55, (20 * 0.4 + 5 * 0.8) / 25),
        (0.8, 0.9, 40, 0.85, 0.875),
    ]


def test_favorite_calibration_any_bin_width():
    """Test that bins of another width are matched by place: a quarter from 0 lands on the quarter ending at 1."""
    bins = [CalibrationBin(0.0, 0.25, 1, 0.1, 0.0), CalibrationBin(0.75, 1.0, 3, 0.9, 1.0)]
    assert _rounded(favorite_calibration(bins)) == [(0.75, 1.0, 4, 0.9, 1.0)]


def test_favorite_calibration_of_predictions():
    """Test the favorite's side of a walk-forward's bins: a 25% first team that lost is a 75% favorite that won."""
    bins = calibration([_prediction(0.25, (0, 3)), _prediction(0.75, (3, 1))], bins=10)
    assert _rounded(favorite_calibration(bins)) == [(0.7, 0.8, 2, 0.75, 1.0)]


def _rounded(bins):
    """Each bin's fields, rounded past float noise (`1 - 0.2` is not exactly `0.8`)."""
    return [tuple(round(value, 9) for value in astuple(item)) for item in bins]


def test_breakdown_groups():
    """Test the groups: all, each tier, experienced and inexperienced, empty groups left out."""
    groups = breakdown(
        [_prediction(0.6, cross_region=True), _prediction(0.6, tier='2', experienced=False, from_lcq=True)]
    )
    assert {name: scores.matches for name, scores in groups.items()} == {
        'all': 2,
        'tier 1': 1,
        'tier 2': 1,
        'experienced': 1,
        'inexperienced': 1,
        'cross-region': 1,
        'from last-chance qualifier': 1,
    }


def test_first_team_share():
    """Test the share of series won by the team listed first."""
    assert first_team_share([_prediction(0.5), _prediction(0.5, (1, 3)), _prediction(0.5, (3, 2))]) == 2 / 3
