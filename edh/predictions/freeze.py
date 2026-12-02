"""Frozen forecasts: every pair of an event's teams, forecast once before it starts and saved, to be scored after.

The teams and their rosters are read from the event's placements on Liquipedia (every slot must be filled), then each
pair is forecast for the event's first day with every model and identity, as tuned by `predict --tune`, from the cached
history (some events' matches can be left out of it, to compare the forecasts with and without them). A frozen file is
never overwritten. Each event gets its own script in `_scripts/` (event page, day, file).
`game_chances`, `blend_weights`, `blend_chances` and `best_pick` read a frozen file back.
"""

# Standard library
import datetime as dt
import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any

# Third-party
from liquipydia import LiquipediaError, Placement

# Local
from ..exceptions import ConfigurationError, DataSourceError
from ..lpdb import LPDB_MAX_PAGE_SIZE, LpdbPlacementClient, page_condition
from .blend import combine
from .constants import IDENTITIES, IDENTITY_NAME, PLAYER_KEY, TBD_TEAM, WIKI
from .evaluate import write_json
from .forecast import Forecast
from .history import read_history
from .lineups import identify_lineups
from .predict import Pair, Picks, Task, forecast_all, latest_picks, select_picks
from .tuning import MODELS

logger = logging.getLogger(__name__)

PLACEMENT_FIELDS = 'opponentname, opponentplayers, qualifier'

# === Freezing ===


@dataclass(frozen=True)
class Event:
    """An event to freeze.

    Attributes:
        page: The event's page.
        day: The event's first day: every forecast is for its start (UTC).
        left_out: Patterns (regular expressions) of the pages whose matches are left out of the history.
    """

    page: str
    day: dt.date
    left_out: tuple[str, ...] = ()


def freeze(client: LpdbPlacementClient, event: Event, path: Path, now: dt.datetime | None = None) -> dict[str, Any]:
    """Forecast every pair of an event's teams with each model and identity, and save the frozen file.

    Args:
        client: An open LPDB client.
        event: The event, and the pages left out of the history.
        path: The frozen file to write.
        now: The time of the freeze, timezone-aware (None: the current time).

    Returns:
        The frozen file's content: the event, the day forecast, when it was frozen, the pages left out of the history,
        the day of the latest match before the event, then the forecasts (`forecasts_content`).

    Raises:
        ConfigurationError: If the file is already frozen, or the event has started.
        DataSourceError: If the event's teams can't be read or aren't all known, the history has no match before the
            event, or a model or identity was never tuned.
    """
    now = now or dt.datetime.now(dt.UTC)
    page, day = event.page, event.day
    when = dt.datetime.combine(day, dt.time(), dt.UTC)
    if path.exists():
        raise ConfigurationError(f'Already frozen: {path} (delete it to freeze again)', file_path=str(path))
    if now >= when:
        raise ConfigurationError(f'Too late to freeze: the event started on {day}', file_path=str(path))
    teams = event_teams(client, page)
    left_out = [re.compile(pattern) for pattern in event.left_out]
    matches = [
        match
        for match in read_history()
        if match.played_at < when and not any(pattern.search(match.page) for pattern in left_out)
    ]
    if not matches:
        raise DataSourceError(f'No match cached before {day}: run `python -m edh.predictions.run`')
    picks = select_picks(latest_picks(), list(product(MODELS, IDENTITIES)))
    pairs = forecast_all(matches, identify_lineups(matches), picks, when, teams)
    content: dict[str, Any] = {
        'event': page,
        'forecast_day': day.isoformat(),
        'frozen_at': now.isoformat(timespec='seconds'),
        'left_out': list(event.left_out),
        'history_through': max(match.played_at for match in matches).date().isoformat(),
        **forecasts_content(teams, picks, pairs),
    }
    new_teams = [team['team'] for team in content['teams'] if team['never_rated'][IDENTITY_NAME]]
    if new_teams:
        logger.warning(
            'Never seen under their name (cold starts for the name and lineup identities): %s', ', '.join(new_teams)
        )
    write_json(content, path)
    return content


# === Teams ===


def event_teams(client: LpdbPlacementClient, page: str) -> dict[str, tuple[str, ...]]:
    """Return the teams of an event and their rosters, from its placements on Liquipedia.

    An event's teams are its placements with a qualifier (how the team got in); the other placements are its final
    places, filled once played.

    Args:
        client: An open LPDB client.
        page: The event's page.

    Returns:
        Each team's roster (player pages, sorted), by team name, sorted.

    Raises:
        DataSourceError: If LPDB fails, the page has no team, or a slot is not filled yet (team or roster unknown).
    """
    try:
        records = list(
            client.placements.paginate(
                WIKI, conditions=page_condition(page), query=PLACEMENT_FIELDS, page_size=LPDB_MAX_PAGE_SIZE
            )
        )
    except LiquipediaError as error:
        raise DataSourceError(f'LPDB placements of {page} unavailable ({error})') from error
    entrants = [placement for placement in map(Placement.model_validate, records) if placement.qualifier]
    if not entrants:
        raise DataSourceError(f'No team on {page} yet')
    unknown = [_unknown(placement) for placement in entrants if not (_named(placement) and _roster(placement))]
    if unknown:
        raise DataSourceError(f'Not every team of {page} is known yet: {", ".join(sorted(unknown))}')
    return dict(sorted((str(placement.opponentname), _roster(placement)) for placement in entrants))


def _roster(placement: Placement) -> tuple[str, ...]:
    """The player pages of a placement, sorted (empty when not filled)."""
    players = placement.opponentplayers or {}
    return tuple(sorted(str(page) for key, page in players.items() if PLAYER_KEY.fullmatch(key) and page))


def _named(placement: Placement) -> bool:
    """Whether a placement names its team (not empty, not `TBD`)."""
    return placement.opponentname not in {None, '', TBD_TEAM}


def _unknown(placement: Placement) -> str:
    """How an unfilled slot is named: its qualifier when the team is not known, else the team without roster."""
    if _named(placement):
        return f'{placement.opponentname} (no roster)'
    return f'{placement.qualifier} winner'


# === Frozen file ===


def forecasts_content(teams: Mapping[str, Sequence[str]], picks: Picks, pairs: Sequence[Pair]) -> dict[str, Any]:
    """Return the forecasts part of a frozen file.

    Args:
        teams: Each team's roster, by name.
        picks: Hyperparameters of each model and identity forecast.
        pairs: The forecasts of every pair.

    Returns:
        The content, ready for JSON: the picks, each team's roster and members never rated per identity, and each
        pair's per-game probability that its first team wins, by model and identity.
    """
    never_rated: dict[str, dict[str, list[str]]] = {team: {} for team in teams}
    for first, second, forecasts in pairs:
        for (_, identity), forecast in forecasts.items():  # the same for every model of an identity
            first_unseen, second_unseen = forecast.unseen
            never_rated[first][identity] = list(first_unseen)
            never_rated[second][identity] = list(second_unseen)
    return {
        'picks': [
            {'model': model, 'identity': identity, 'params': dict(params)}
            for (model, identity), params in picks.items()
        ],
        'teams': [
            {'team': team, 'roster': list(roster), 'never_rated': never_rated[team]} for team, roster in teams.items()
        ],
        'pairs': [
            {'first': first, 'second': second, 'game_probability': _by_model(forecasts)}
            for first, second, forecasts in pairs
        ],
    }


def _by_model(forecasts: Mapping[Task, Forecast]) -> dict[str, dict[str, float]]:
    """Per-game probabilities of the first team, by model then identity."""
    probabilities: dict[str, dict[str, float]] = {}
    for (model, identity), forecast in forecasts.items():
        probabilities.setdefault(model, {})[identity] = forecast.game_probability
    return probabilities


# === Reading a frozen file ===


def game_chances(frozen: Mapping[str, Any], model: str, identity: str) -> dict[tuple[str, str], float]:
    """Return the frozen per-game chance of every ordered pair of teams, for one model and identity.

    Args:
        frozen: A frozen file's content.
        model: The rating model.
        identity: The identity it rates.

    Returns:
        The chance that the first team of the pair wins a game, both orders given.

    Raises:
        DataSourceError: If the file holds no forecast for that model and identity.
    """
    if not any(pick['model'] == model and pick['identity'] == identity for pick in frozen['picks']):
        raise DataSourceError(f'The frozen file holds no {model} / {identity} forecast')
    return _chances(frozen, lambda probabilities: float(probabilities[model][identity]))


def blend_weights(frozen: Mapping[str, Any], tunings: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, float]]:
    """Return the blends' weights of the tuning that set the frozen picks.

    Args:
        frozen: A frozen file's content.
        tunings: Saved tunings (`forecast_params.json` contents); the first whose every pick is the frozen file's gives
            the weights.

    Returns:
        Each blended identity's weights by model; none when no tuning holds the frozen picks or blends.
    """
    matching = _matching(frozen, tunings)
    blends = matching[0].get('blends', []) if matching else []
    return {blend['identity']: blend['params'] for blend in blends}


def blend_chances(
    frozen: Mapping[str, Any], identity: str, weights: Mapping[str, float]
) -> dict[tuple[str, str], float]:
    """Return the blend's per-game chance of every ordered pair of teams, from the frozen models' chances.

    Args:
        frozen: A frozen file's content.
        identity: The identity blended.
        weights: The blend's weights by model (`blend_weights`).

    Returns:
        The chance that the first team of the pair wins a game, both orders given.
    """
    return _chances(
        frozen, lambda probabilities: combine({model: probabilities[model][identity] for model in weights}, weights)
    )


def _chances(
    frozen: Mapping[str, Any], chance: Callable[[Mapping[str, Mapping[str, float]]], float]
) -> dict[tuple[str, str], float]:
    """Both orders of every frozen pair, with the chance read from its probabilities by model and identity."""
    chances = {}
    for pair in frozen['pairs']:
        first = chance(pair['game_probability'])
        chances[pair['first'], pair['second']], chances[pair['second'], pair['first']] = first, 1 - first
    return chances


def best_pick(frozen: Mapping[str, Any], tunings: Sequence[Mapping[str, Any]]) -> Task:
    """Return the frozen model or blend, and identity, with the lowest tuning log loss, from the tuning of the picks.

    A blend starts from its best model and only lowers the tuning log loss, so when the tuning holds blends the pick is
    one of them (the blend on players for the RLCS 2027 Kick-Off).

    Args:
        frozen: A frozen file's content.
        tunings: Saved tunings (`forecast_params.json` contents); the one whose every pick is the frozen file's scores
            them.

    Returns:
        The model (`blend` for a blend, read with `blend_chances`) and identity.

    Raises:
        DataSourceError: If no tuning holds the frozen picks.
    """
    matching = _matching(frozen, tunings)
    if not matching:
        raise DataSourceError('No saved tuning holds the frozen picks: pass the model and identity')
    candidates = [*matching[0]['results'], *matching[0].get('blends', [])]
    best = min(candidates, key=lambda result: result['tuning']['log_loss'])
    return best['model'], best['identity']


def _matching(frozen: Mapping[str, Any], tunings: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The saved tunings whose picks are exactly the frozen file's."""
    picks = {(pick['model'], pick['identity']): pick['params'] for pick in frozen['picks']}
    return [
        tuning
        for tuning in tunings
        if {(result['model'], result['identity']): result['params'] for result in tuning['results']} == picks
    ]
