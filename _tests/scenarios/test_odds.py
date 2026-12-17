"""Tests for edh/scenarios/odds.py - score odds from a rating model."""

# Standard library
import datetime as dt
import logging

# Third-party
import pytest

# Local
from edh import paths
from edh.exceptions import DataSourceError
from edh.predictions.evaluate import write_json
from edh.scenarios import odds
from edh.scenarios.outcomes import series_scores

from ..conftest import make_league, make_series
from ..predictions.conftest import weekly_wins

START = dt.datetime(2026, 10, 1, 18, tzinfo=dt.UTC)
WHEN = START + dt.timedelta(weeks=12)
LEAGUE = make_league()  # Bo5


def _matches():
    """Team A beats Team B 3-1 every week."""
    return weekly_wins(START, 10)


@pytest.fixture
def history(monkeypatch, tmp_path):
    """The small history, `_data/` in a temporary folder holding an Elo tuning and a blend on names."""
    monkeypatch.setattr(odds, 'read_history', _matches)
    monkeypatch.setattr(paths, 'DATA_DIR', tmp_path)
    tuning = {
        'results': [{'model': 'elo', 'identity': 'name', 'params': {'k': 40}}],
        'blends': [{'model': 'blend', 'identity': 'name', 'params': {'elo': 1.0, 'glicko2': 0.0}}],
    }
    write_json(tuning, tmp_path / 'predictions' / '2026-12-01' / 'forecast_params.json')
    return odds.load_history()


def test_load_history_rejects_an_empty_history(monkeypatch):
    """Test that an empty history is a data error, pointing at the history command."""
    monkeypatch.setattr(odds, 'read_history', list)
    with pytest.raises(DataSourceError, match=r'history is empty'):
        odds.load_history()


def test_model_odds_favor_the_stronger_team(history):
    """Test that the model's odds cover a series' final scores, the team that always won favored."""
    elo = odds.model_odds(history, 'elo', 'name', WHEN, LEAGUE)
    chances = elo.chances(make_series(1, 'Team A', 'Team B'))
    assert elo.label == 'elo_name'
    assert set(chances) == set(series_scores(3))
    assert sum(chances.values()) == pytest.approx(1)
    assert sum(share for (first, _), share in chances.items() if first == 3) > 0.6


def test_model_odds_start_from_the_current_score(history):
    """Test that a series in progress keeps its reachable scores, and that a series already won is certain."""
    elo = odds.model_odds(history, 'elo', 'name', WHEN, LEAGUE)
    assert set(elo.chances(make_series(1, 'Team A', 'Team B', 2, 2, finished=False))) == {(3, 2), (2, 3)}
    assert elo.chances(make_series(1, 'Team A', 'Team B', 1, 3, finished=False)) == {(1, 3): 1.0}


def test_blend_leaves_out_models_without_weight(history):
    """Test that a blend pools its weighted models only: all on Elo, it gives Elo's odds."""
    series = make_series(1, 'Team A', 'Team B')
    blend = odds.model_odds(history, 'blend', 'name', WHEN, LEAGUE)
    assert blend.label == 'blend_name'
    elo = odds.model_odds(history, 'elo', 'name', WHEN, LEAGUE)
    assert blend.chances(series) == pytest.approx(elo.chances(series))


@pytest.mark.parametrize(
    ('model', 'message'), [('blend', 'No blend tuned for players'), ('elo', 'No tuned hyperparameters for elo')]
)
def test_model_odds_need_a_tuning(history, model, message):
    """Test that a model or a blend never tuned for the identity is a data error."""
    with pytest.raises(DataSourceError, match=message):
        odds.model_odds(history, model, 'players', WHEN, LEAGUE)


def test_model_odds_follow_former_names(history, caplog):
    """Test that a renamed team keeps the rating of its former name, and a team unknown under every name stays new."""
    renamed = make_league(team_aliases={'Team A': 'Team Alpha', 'Old C': 'Team C'})
    expected = odds.model_odds(history, 'elo', 'name', WHEN, LEAGUE).chances(make_series(1, 'Team A', 'Team B'))
    elo = odds.model_odds(history, 'elo', 'name', WHEN, renamed)
    with caplog.at_level(logging.WARNING):
        assert elo.chances(make_series(1, 'Team Alpha', 'Team B')) == pytest.approx(expected)
        elo.chances(make_series(2, 'Team C', 'Team B'))
    assert 'Team Alpha' not in caplog.text
    assert 'Team C: never rated by elo' in caplog.text


def test_model_odds_note_cold_starts_once(history, caplog):
    """Test that a team the history never rated is logged once, however many series it plays."""
    elo = odds.model_odds(history, 'elo', 'name', WHEN, LEAGUE)
    with caplog.at_level(logging.WARNING):
        elo.chances(make_series(1, 'Team A', 'Team C'))
        elo.chances(make_series(2, 'Team C', 'Team B'))
    assert caplog.text.count('Team C: never rated by elo') == 1
