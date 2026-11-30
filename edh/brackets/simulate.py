"""Monte Carlo simulation of a double-elimination bracket: each team's chance of every final placement.

Each match's winner is drawn from the series chance the caller gives (so the model and the series length of each match
are the caller's). A team's placement follows from the match that eliminates it: losers of the same round share the
places left after the teams eliminated later; the final's winner is 1st and its loser 2nd.
"""

# Standard library
from collections.abc import Callable, Sequence

# Third-party
import numpy as np

# Local
from ..exceptions import DataSourceError
from .bracket import BracketMatch, Source, round_of, teams

SeriesChance = Callable[[str, str, BracketMatch], float]  # first team, second team, match → first team wins
CHAMPION = '1'


def placements(bracket: Sequence[BracketMatch]) -> dict[str, str]:
    """Return the placement of each match's loser when it is eliminated there, best first.

    Args:
        bracket: The bracket's matches, in play order.

    Returns:
        The placement (`2`, `3`, `5-6`...) by id of each match whose loser leaves the bracket, the final first.

    Raises:
        DataSourceError: If the bracket hasn't exactly one final (a match whose winner goes nowhere).
    """
    referenced = {(slot.kind, slot.value) for match in bracket for slot in match.slots}
    finals = [match.match_id for match in bracket if ('winner', match.match_id) not in referenced]
    if len(finals) != 1:
        raise DataSourceError(f'A bracket needs one final, found {len(finals)}: {", ".join(finals)}')
    eliminating: dict[str, list[str]] = {}
    for match in bracket:
        if ('loser', match.match_id) not in referenced and match.match_id != finals[0]:
            eliminating.setdefault(round_of(match.match_id), []).append(match.match_id)
    labels = {finals[0]: '2'}
    place = 3
    for _, match_ids in sorted(eliminating.items(), reverse=True):  # the later the round, the better the place
        last = place + len(match_ids) - 1
        labels |= dict.fromkeys(match_ids, str(place) if last == place else f'{place}-{last}')
        place = last + 1
    return labels


def simulate(
    bracket: Sequence[BracketMatch], series_chance: SeriesChance, samples: int, seed: int = 0
) -> dict[str, dict[str, float]]:
    """Play the bracket many times and return each team's share of every placement.

    Args:
        bracket: The bracket's matches, in play order (each slot's source played before).
        series_chance: The chance that a match's first team wins it, given both teams and the match.
        samples: Brackets played.
        seed: Seed of the random draws (the same seed, the same shares).

    Returns:
        For each seeded team, its share of each placement (`1`, `2`, `3`...), best first.

    Raises:
        DataSourceError: If a slot waits for a match not played before it, or the bracket hasn't one final.
    """
    _check_order(bracket)
    labels = placements(bracket)
    final = next(iter(labels))
    order = [CHAMPION, *dict.fromkeys(labels.values())]
    counts = {team: dict.fromkeys(order, 0) for team in teams(bracket)}
    chances: dict[tuple[str, str, str], float] = {}
    draws = np.random.default_rng(seed).random((samples, len(bracket)))
    for row in draws:
        winners: dict[str, str] = {}
        losers: dict[str, str] = {}
        for index, match in enumerate(bracket):
            first, second = (_team(slot, winners, losers) for slot in match.slots)
            key = (first, second, match.match_id)
            if key not in chances:
                chances[key] = series_chance(first, second, match)
            won = row[index] < chances[key]  # draws lie in [0, 1): a 0 chance never wins, a 1 always does
            winners[match.match_id], losers[match.match_id] = (first, second) if won else (second, first)
            if match.match_id in labels:
                counts[losers[match.match_id]][labels[match.match_id]] += 1
        counts[winners[final]][CHAMPION] += 1
    return {team: {label: count / samples for label, count in shares.items()} for team, shares in counts.items()}


def _check_order(bracket: Sequence[BracketMatch]) -> None:
    """Fail when a slot waits for a match that isn't played before it."""
    played: set[str] = set()
    for match in bracket:
        waiting = [slot.value for slot in match.slots if slot.kind != 'seed' and slot.value not in played]
        if waiting:
            raise DataSourceError(f'Match {match.match_id} waits for {", ".join(waiting)}, not played before it')
        played.add(match.match_id)


def _team(slot: Source, winners: dict[str, str], losers: dict[str, str]) -> str:
    """The team a slot holds once its source is decided."""
    if slot.kind == 'seed':
        return slot.value
    return winners[slot.value] if slot.kind == 'winner' else losers[slot.value]
