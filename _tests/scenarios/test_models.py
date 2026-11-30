"""Tests for edh/scenarios/models.py - series, league format and outcome models."""

# Third-party
import pytest

# Local
from edh.exceptions import ScenarioError
from edh.scenarios.models import (
    EvaluationOptions,
    EventInfo,
    QualificationSlot,
    RankGroup,
    ScenarioReport,
    Series,
    TeamOutlook,
    Theme,
    Tiebreaker,
)

from ..conftest import make_league

# === Series ===


@pytest.mark.parametrize(
    ('kwargs', 'message'),
    [
        ({'round': 0}, 'round'),
        ({'team_1': ''}, 'empty'),
        ({'team_2': 'A'}, 'itself'),
        ({'score_1': -1}, 'scores'),
    ],
)
def test_series_validation(kwargs, message):
    """Test that invalid series are rejected."""
    values = {'round': 1, 'team_1': 'A', 'team_2': 'B'} | kwargs
    with pytest.raises(ValueError, match=message):
        Series(**values)


def test_series_renamed():
    """Test that aliases map old team names to current ones."""
    series = Series(1, 'Old', 'B', 3, 0, finished=True)
    assert series.renamed({'Old': 'New'}).teams == ('New', 'B')
    assert series.renamed({}).teams == ('Old', 'B')


# === Tiebreaker ===


@pytest.mark.parametrize(
    ('value', 'name', 'context'),
    [('gamediff', 'gamediff', 'full'), ('ml.gamediff', 'gamediff', 'ml'), ('manual', 'manual', 'full')],
)
def test_tiebreaker_parse(value, name, context):
    """Test that Liquipedia identifiers are parsed and printed back unchanged."""
    tiebreaker = Tiebreaker.parse(value)
    assert (tiebreaker.name, tiebreaker.context) == (name, context)
    assert str(tiebreaker) == value


@pytest.mark.parametrize(
    ('value', 'message'),
    [('buchholz', 'Unsupported tiebreaker'), ('h2hcs.gamediff', 'context'), ('ml.manual', 'mini-league')],
)
def test_tiebreaker_rejects_unsupported(value, message):
    """Test that unsupported identifiers and contexts are rejected."""
    with pytest.raises(ValueError, match=message):
        Tiebreaker.parse(value)


# === League format ===


@pytest.mark.parametrize(('first', 'last'), [(0, 4), (5, 4)])
def test_qualification_slot_rejects_bad_range(first, last):
    """Test that rank ranges must be 1-based and ordered."""
    with pytest.raises(ValueError, match='rank range'):
        QualificationSlot('Playoffs', first, last)


def test_qualification_slot_rejects_empty_label():
    """Test that a slot needs a label."""
    with pytest.raises(ValueError, match='label'):
        QualificationSlot('', 1, 4)


@pytest.mark.parametrize(('best_of', 'wins_needed'), [(1, 1), (5, 3), (7, 4)])
def test_league_wins_needed(best_of, wins_needed):
    """Test the number of games needed to win a series."""
    assert make_league(best_of=best_of).wins_needed == wins_needed


@pytest.mark.parametrize('best_of', [-1, 0, 4])
def test_league_rejects_invalid_best_of(best_of):
    """Test that series lengths must be positive and odd."""
    with pytest.raises(ValueError, match='best_of'):
        make_league(best_of=best_of)


def test_league_requires_tiebreakers():
    """Test that a league needs at least one tiebreaker."""
    with pytest.raises(ValueError, match='tiebreaker'):
        make_league(tiebreakers=())


@pytest.mark.parametrize('walkover_games', [-1, 0])
def test_league_rejects_walkover_games_below_one(walkover_games):
    """Test that a walkover credits at least one game to its winner (else it would be a draw)."""
    with pytest.raises(ValueError, match='walkover_games'):
        make_league(walkover_games=walkover_games)


@pytest.mark.parametrize(('walkover_games', 'score'), [(None, 3), (1, 1)])
def test_league_walkover_score(walkover_games, score):
    """Test that a walkover credits the games needed to win a Bo5 by default, else `walkover_games`."""
    assert make_league(best_of=5, walkover_games=walkover_games).walkover_score == score


# === Outcomes ===


def test_rank_group_properties():
    """Test the rank range and resolution of a group."""
    assert RankGroup(3, ('A', 'B')).last == 4
    assert not RankGroup(3, ('A', 'B')).resolved
    assert RankGroup(1, ('A',)).resolved


def test_team_outlook_expected_rank():
    """Test the mean rank of a team."""
    outlook = TeamOutlook('A', (0.5, 0.5, 0.0), {}, {}, {}, 0.0)
    assert outlook.expected_rank == pytest.approx(1.5)


@pytest.mark.parametrize(('method', 'exact'), [('exhaustive', True), ('winnersfirst', True), ('montecarlo', False)])
def test_scenario_report_exact(method, exact):
    """Test that exhaustive and winners-first reports are exact, Monte Carlo ones estimated."""
    assert ScenarioReport('League', method, 1, 0, ()).exact is exact


def test_scenario_report_without_teams_has_no_slot_labels():
    """Test that a report without teams has no qualification slot labels."""
    assert ScenarioReport('League', 'exhaustive', 1, 0, ()).slot_labels == []


# === Event and theme ===


def test_event_info_defaults_to_unknown_organizers():
    """Test that event details default to no organizers."""
    assert EventInfo().organizers == ()


@pytest.mark.parametrize('color', ['#0443c8', '#0443C861', '#ABCDEF'])
def test_theme_accepts_hex_colors(color):
    """Test that themes take #rrggbb and #rrggbbaa colors."""
    assert Theme(background=color).background == color


@pytest.mark.parametrize('color', ['blue', '#fff', '#0443c8a', 'rgb(4, 67, 200)', '#0443c8 '])
def test_theme_rejects_other_colors(color):
    """Test that themes reject named, short and functional colors."""
    with pytest.raises(ValueError, match='theme color glow'):
        Theme(glow=color)


@pytest.mark.parametrize(('kwargs', 'message'), [({'samples': 0}, 'samples'), ({'workers': 0}, 'workers')])
def test_evaluation_options_validation(kwargs, message):
    """Test that sample and worker counts below 1 are rejected."""
    with pytest.raises(ScenarioError, match=message):
        EvaluationOptions(**kwargs)
