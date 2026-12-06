"""Score odds of the remaining series from a rating model of `edh.predictions`.

Each remaining series gets its first team's per-game chance from a model trained on the history before the forecast
time (`Forecaster`, with the saved tuning's hyperparameters, each team by its latest lineup and roster in the history).
Games are taken as independent, so the series' final scores follow `score_distribution` from its current score. A
blend pools its models' chances in log-odds with its saved weights (`blend.combine`).
"""

# Standard library
import datetime as dt
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# Local
from ..exceptions import DataSourceError
from ..predictions.blend import combine
from ..predictions.constants import MODEL_BLEND
from ..predictions.forecast import Forecast, Forecaster, Side
from ..predictions.history import read_history
from ..predictions.lineups import identify_lineups
from ..predictions.models import Lineups, PlayedMatch
from ..predictions.predict import latest_tunings, select_picks
from ..predictions.series import score_distribution
from ..predictions.tuning import MODELS
from .models import LeagueConfig, Odds, Series

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class History:
    """The match history the models learn from, with its lineup identity (read once per run).

    Attributes:
        matches: Played matches.
        lineups: Lineup identity over them.
    """

    matches: Sequence[PlayedMatch]
    lineups: Lineups


def load_history() -> History:
    """Read the local LPDB match history and identify its lineups.

    Returns:
        The history.

    Raises:
        DataSourceError: If the history is empty.
    """
    matches = read_history()
    if not matches:
        raise DataSourceError('The match history is empty: run `python -m edh.predictions.run` first')
    return History(matches, identify_lineups(matches))


def odds_label(model: str, identity: str) -> str:
    """Return how outlooks label a model's odds.

    Args:
        model: The rating model, or `blend`.
        identity: The identity it rates.

    Returns:
        `<model>_<identity>`, e.g. `blend_players`.
    """
    return f'{model}_{identity}'


def model_odds(history: History, model: str, identity: str, when: dt.datetime, config: LeagueConfig) -> Odds:
    """Build the odds of a rating model (or a blend) for the remaining series of a league.

    A team the history doesn't know under its current name is looked up under its former names (the league's
    `team_aliases`), so a team renamed during the league keeps its rating.

    Args:
        history: The match history.
        model: `elo`, `glicko2`, `bradley_terry` or `blend`.
        identity: Who the ratings follow: `name`, `lineup` or `players`.
        when: Time of the forecasts, timezone-aware: only matches before it are learned from.
        config: The league (series length, team aliases).

    Returns:
        The odds, labelled by `odds_label`.

    Raises:
        DataSourceError: If the model, or a blend's models, were never tuned for the identity.
    """
    wins_needed = config.wins_needed
    former: dict[str, list[str]] = {}
    for old, current in config.team_aliases.items():
        former.setdefault(current, []).append(old)
    picks, blends = latest_tunings()
    weights = _weights(blends, model, identity)
    params = select_picks(picks, [(name, identity) for name in weights])
    forecasters = {
        name: Forecaster(
            history.matches, history.lineups, identity, MODELS[name].factory(**params[name, identity]), when
        )
        for name in weights
    }
    noted: set[str] = set()

    def chances(series: Series) -> dict[tuple[int, int], float]:
        """Return the final score probabilities of a remaining series, from the models' per-game chances."""
        current = (series.score_1, series.score_2)
        if max(current) == wins_needed:
            return {current: 1.0}  # already won, not flagged finished yet
        probabilities: dict[str, float] = {}
        for name, forecaster in forecasters.items():
            first, second = (_side(forecaster, team, former.get(team, [])) for team in series.teams)
            forecast = forecaster.forecast(first, second)
            probabilities[name] = forecast.game_probability
            _note_unseen(forecast, name, noted)
        return score_distribution(combine(probabilities, weights), wins_needed, current)

    return Odds(odds_label(model, identity), chances)


def _side(forecaster: Forecaster, team: str, former: Sequence[str]) -> Side:
    """A team as the forecaster rates it: under its current name, else the first former name the history knows."""
    sides = [forecaster.side(name) for name in (team, *former)]
    known = [side for side in sides if side.lineup_id is not None]
    return (known or sides)[0]


def _weights(blends: Mapping[tuple[str, str], Mapping[str, float]], model: str, identity: str) -> dict[str, float]:
    """The models pooled and their weights: the blend's saved weights (models of weight 0 left out), else the model."""
    if model != MODEL_BLEND:
        return {model: 1.0}
    weights = blends.get((model, identity))
    if weights is None:
        raise DataSourceError(f'No blend tuned for {identity}: run `python -m edh.predictions.predict --tune`')
    return {name: float(weight) for name, weight in weights.items() if weight}


def _note_unseen(forecast: Forecast, model: str, noted: set[str]) -> None:
    """Log, once per team, the members of a forecast's sides that the history never rated (cold starts)."""
    for position, side in enumerate((forecast.first, forecast.second)):
        members = forecast.unseen[position]
        if members and side.team not in noted:
            noted.add(side.team)
            logger.warning('%s: never rated by %s (%s)', side.team, model, ', '.join(members))
