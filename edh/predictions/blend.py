"""Blend of the rating models: Elo, Glicko-2 and Bradley-Terry pooled in log-odds.

The three models err differently: Elo reacts fast to recent form, Bradley-Terry refits every strength on all past
games, Glicko-2 tracks how sure each rating is. The blend of an identity weighs its three models: its per-game
probability is the logistic of a weighted sum of their log-odds, the weights non-negative and adding up to 1. They are
fitted on the tuning season's series log loss (each model with its tuned hyperparameters), then the evaluation season
is scored once with them, like every model. Built from the models' predictions: no replay of its own.
"""

# Standard library
import math
from collections.abc import Mapping, Sequence
from dataclasses import replace

# Third-party
import numpy as np
from scipy.optimize import minimize

# Local
from .constants import BLEND_DIGITS, BLENDED, MODEL_BLEND
from .evaluation import Prediction, clip, score
from .series import series_probability
from .tuning import Params, Result

# === Pooling ===


def combine(probabilities: Mapping[str, float], weights: Mapping[str, float]) -> float:
    """Return the blended per-game probability: the logistic of the weighted sum of the models' log-odds.

    Args:
        probabilities: Each model's per-game probability that the first team wins.
        weights: Each blended model's weight.

    Returns:
        The blend's per-game probability.
    """
    log_odds = sum(weight * _logit(probabilities[model]) for model, weight in weights.items())
    return 1 / (1 + math.exp(-log_odds))


def _logit(p: float) -> float:
    """Log-odds of a probability, kept finite."""
    p = clip(p)
    return math.log(p / (1 - p))


# === Fitting ===


def blend_all(results: Sequence[Result]) -> list[Result]:
    """Blend the models of every identity whose three blended models were all tuned.

    Args:
        results: Tuned models, all on the same seasons.

    Returns:
        One blend per such identity, in the order the identities first appear.
    """
    by_identity: dict[str, dict[str, Result]] = {}
    for result in results:
        by_identity.setdefault(result.identity, {})[result.model] = result
    return [fit(models) for models in by_identity.values() if all(model in models for model in BLENDED)]


def fit(models: Mapping[str, Result]) -> Result:
    """Fit the blend's weights on the tuning season, then blend the evaluation season with them.

    Args:
        models: Results of one identity by model, the blended ones included.

    Returns:
        The blend as a result: its weights as hyperparameters (rounded to `BLEND_DIGITS` decimals, those at 0 on a
        bound), no trials.
    """
    [(identity, seasons)] = {(result.identity, result.seasons) for result in models.values()}
    tuning = _joined({model: models[model].tuning_predictions for model in BLENDED})
    evaluation = _joined({model: models[model].predictions for model in BLENDED})

    def loss(point: np.ndarray) -> float:
        """Series log loss of the tuning season with these weights."""
        return score(_blended(tuning, _weights(point))).log_loss

    def total(point: np.ndarray) -> float:
        """How far the weights are from adding up to 1."""
        return float(point.sum()) - 1

    vertices = np.eye(len(BLENDED))  # each model alone
    found = minimize(
        loss,
        min(vertices, key=loss),  # from the best single model
        method='SLSQP',
        bounds=[(0.0, 1.0)] * len(BLENDED),
        constraints=[{'type': 'eq', 'fun': total}],
    )
    weights = {model: round(weight, BLEND_DIGITS) for model, weight in _weights(found.x).items()}
    blended = _blended(tuning, weights)
    at_bound = tuple(model for model, weight in weights.items() if weight == 0)
    return Result(
        MODEL_BLEND,
        identity,
        seasons,
        weights,
        score(blended),
        tuple(_blended(evaluation, weights)),
        (),
        at_bound,
        tuple(blended),
    )


def _weights(point: np.ndarray) -> Params:
    """The weights of a point, by blended model."""
    return {model: float(point[index]) for index, model in enumerate(BLENDED)}


def _joined(predictions: Mapping[str, Sequence[Prediction]]) -> list[tuple[Prediction, dict[str, float]]]:
    """Each match the first blended model predicted, with every blended model's per-game probability of it."""
    chances: dict[str, dict[str, float]] = {}
    for model, predicted in predictions.items():
        for prediction in predicted:
            chances.setdefault(prediction.match_id, {})[model] = prediction.game_probability
    return [(prediction, chances[prediction.match_id]) for prediction in predictions[BLENDED[0]]]


def _blended(
    joined: Sequence[tuple[Prediction, Mapping[str, float]]], weights: Mapping[str, float]
) -> list[Prediction]:
    """The predictions with the blend's per-game and series probabilities."""
    return [_with_chance(prediction, combine(probabilities, weights)) for prediction, probabilities in joined]


def _with_chance(prediction: Prediction, p: float) -> Prediction:
    """A prediction with another per-game probability, its series probability following."""
    return replace(prediction, game_probability=p, series_probability=series_probability(p, max(prediction.games)))
