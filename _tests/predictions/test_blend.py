"""Tests for edh/predictions/blend.py - the rating models pooled in log-odds."""

# Third-party
import pytest

# Local
from edh.predictions import blend
from edh.predictions.evaluation import Prediction, score
from edh.predictions.series import series_probability
from edh.predictions.tuning import EVALUATION, Result

SURE, UNSURE = 0.8, 0.5  # a model's chance for the winner when it knows, when it doesn't


def _prediction(index: int, season, winner_chance):
    """Match `index` of a season, won by the first team on even indexes; the model gives its winner this chance."""
    first_won = index % 2 == 0
    p = winner_chance if first_won else 1 - winner_chance
    games = (3, 1) if first_won else (1, 3)
    return Prediction(f'{season}-{index:03d}', season, '1', True, p, series_probability(p, 3), games)


def _result(model, identity, chance):
    """A tuned model whose chance for the winner of match `index` is `chance(index)`, on both seasons."""
    tuning, evaluation = (
        tuple(_prediction(index, season, chance(index)) for index in range(40))
        for season in (EVALUATION.tuning, EVALUATION.evaluation)
    )
    return Result(model, identity, EVALUATION, {}, score(tuning), evaluation, (), (), tuning)


def _knows_half(first_half):
    """A model sure of the winners of one half of the matches (the first or the second), unsure of the others."""
    return lambda index: SURE if (index < 20) == first_half else UNSURE


def _models(identity='players'):
    """Elo and Glicko-2 each sure of half the matches, Bradley-Terry of none."""
    return {
        'elo': _result('elo', identity, _knows_half(first_half=True)),
        'glicko2': _result('glicko2', identity, _knows_half(first_half=False)),
        'bradley_terry': _result('bradley_terry', identity, lambda _: UNSURE),
    }


def test_combine_pools_log_odds():
    """Test that the blend is the logistic of the weighted log-odds, a probability of 0 or 1 kept finite."""
    assert blend.combine({'a': 0.8, 'b': 0.2}, {'a': 0.5, 'b': 0.5}) == pytest.approx(0.5)
    assert blend.combine({'a': 0.8, 'b': 0.5}, {'a': 1, 'b': 0}) == pytest.approx(0.8)
    assert blend.combine({'a': 0.8, 'b': 0.9}, {'a': 0.5}) == pytest.approx(2 / 3)  # sqrt(4) / (1 + sqrt(4))
    assert blend.combine({'a': 1.0}, {'a': 1}) == pytest.approx(1 - 1e-6)


def test_fit_weighs_what_each_model_knows():
    """Test that two models sure of different matches share the weight, a model sure of nothing gets none."""
    result = blend.fit(_models())
    assert (result.model, result.identity, result.seasons, result.trials) == ('blend', 'players', EVALUATION, ())
    weights = result.params
    assert list(weights) == ['elo', 'glicko2', 'bradley_terry']
    assert weights == {
        'elo': pytest.approx(0.5, abs=1e-3),
        'glicko2': pytest.approx(0.5, abs=1e-3),
        'bradley_terry': pytest.approx(0, abs=1e-3),
    }
    assert result.at_bound == ('bradley_terry',)
    expected = blend.combine({'elo': SURE, 'glicko2': UNSURE, 'bradley_terry': UNSURE}, weights)
    assert result.predictions[0].game_probability == pytest.approx(expected)
    assert result.predictions[0].series_probability == pytest.approx(series_probability(expected, 3))
    assert result.predictions[1].game_probability == pytest.approx(1 - expected)  # the second team won
    assert result.tuning == score(result.tuning_predictions)
    assert result.tuning.log_loss < min(model.tuning.log_loss for model in _models().values())
    assert len(result.predictions) == len(result.tuning_predictions) == 40
    assert {prediction.season for prediction in result.predictions} == {EVALUATION.evaluation}


def test_fit_joins_predictions_by_match():
    """Test that each model's predictions are matched by match id, whatever their order."""
    models = _models()
    glicko2 = models['glicko2']
    models['glicko2'] = Result(
        'glicko2',
        'players',
        EVALUATION,
        {},
        glicko2.tuning,
        glicko2.predictions[::-1],
        (),
        (),
        glicko2.tuning_predictions,
    )
    assert blend.fit(models).predictions == blend.fit(_models()).predictions


def test_fit_on_a_single_model():
    """Test that a model sure of every match takes all the weight, on a bound like the others' zero weights."""
    models = _models() | {'glicko2': _result('glicko2', 'players', lambda _: SURE)}
    result = blend.fit(models)
    assert result.params['glicko2'] == pytest.approx(1, abs=1e-3)
    assert result.at_bound == ('elo', 'bradley_terry')


def test_blend_all_needs_the_three_models():
    """Test that each identity with the three blended models gets a blend, other identities and models ignored."""
    lineup = _models('lineup')
    results = [
        _result('uniform', 'name', lambda _: UNSURE),
        lineup['elo'],
        *_models('name').values(),
        lineup['glicko2'],
    ]
    assert [(result.model, result.identity) for result in blend.blend_all(results)] == [('blend', 'name')]
    assert blend.blend_all([*results, lineup['bradley_terry']])[0].identity == 'name'  # first identity seen first
    assert blend.blend_all([]) == []
