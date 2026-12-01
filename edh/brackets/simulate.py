"""Monte Carlo simulation of a double-elimination bracket: each team's chance of every final placement.

Each match's winner is drawn from the series chance the caller gives (so the model and the series length of each match
are the caller's). A team's placement follows from where it leaves the bracket: the winners of the matches whose winner
goes nowhere first (the champion, or the qualifiers of a bracket that stops early, upper bracket first), then the
losers eliminated, the latest round best. Teams leaving at the same stage share a range of places, or split it by seed
when the caller gives the seed order.
"""

# Standard library
from collections.abc import Callable, Sequence

# Third-party
import numpy as np

# Local
from ..exceptions import DataSourceError
from .bracket import BracketMatch, Source, round_of, teams

SeriesChance = Callable[[str, str, BracketMatch], float]  # first team, second team, match → first team wins


def placements(bracket: Sequence[BracketMatch]) -> dict[Source, str]:
    """Return the placement of each team leaving the bracket, by where it leaves, best first.

    Args:
        bracket: The bracket's matches, in play order.

    Returns:
        The placement (`1`, `2`, `5-6`...) by the winner of each match whose winner goes nowhere (upper bracket first),
        then by the loser of each match whose loser goes nowhere (the latest round first).
    """
    referenced = {slot for match in bracket for slot in match.slots}
    stages: dict[tuple[int, int], list[Source]] = {}  # (0, lower) for qualifiers, (1, -round) for the eliminated
    for match in bracket:
        winner, loser = Source('winner', match.match_id), Source('loser', match.match_id)
        if winner not in referenced:
            stages.setdefault((0, int(match.lower)), []).append(winner)
        if loser not in referenced:
            stages.setdefault((1, -int(round_of(match.match_id)[1:])), []).append(loser)
    labels: dict[Source, str] = {}
    place = 1
    for _, leaving in sorted(stages.items()):
        last = place + len(leaving) - 1
        labels |= dict.fromkeys(leaving, str(place) if last == place else f'{place}-{last}')
        place = last + 1
    return labels


def simulate(
    bracket: Sequence[BracketMatch],
    series_chance: SeriesChance,
    samples: int,
    seed: int = 0,
    seed_order: Sequence[str] | None = None,
) -> dict[str, dict[str, float]]:
    """Play the bracket many times and return each team's share of every placement.

    Args:
        bracket: The bracket's matches, in play order (each slot's source played before).
        series_chance: The chance that a match's first team wins it, given both teams and the match.
        samples: Brackets played.
        seed: Seed of the random draws (the same seed, the same shares).
        seed_order: The teams by seed, best first, to split shared places by seed (e.g. `layout_seeds`); None keeps
            them shared.

    Returns:
        For each seeded team, its share of each placement (`1`, `2`, `3`...), best first.

    Raises:
        DataSourceError: If a slot waits for a match not played before it, or the seed order isn't the bracket's teams.
    """
    _check_order(bracket)
    labels = placements(bracket)
    seeded = list(teams(bracket))
    if seed_order is not None and sorted(seed_order) != sorted(seeded):
        raise DataSourceError(
            f'The seed order ({", ".join(seed_order)}) is not the bracket teams ({", ".join(seeded)})'
        )
    order = list(dict.fromkeys(labels.values())) if seed_order is None else [str(n) for n in range(1, len(labels) + 1)]
    counts = {team: dict.fromkeys(order, 0) for team in seeded}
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
        for team, label in _placed(labels, winners, losers, seed_order):
            counts[team][label] += 1
    return {team: {label: count / samples for label, count in shares.items()} for team, shares in counts.items()}


def _placed(
    labels: dict[Source, str], winners: dict[str, str], losers: dict[str, str], seed_order: Sequence[str] | None
) -> list[tuple[str, str]]:
    """Each team's placement in one played bracket, shared places split by seed when a seed order is given."""
    sharing: dict[str, list[str]] = {}
    for source, label in labels.items():
        sharing.setdefault(label, []).append(_team(source, winners, losers))
    if seed_order is None:
        return [(team, label) for label, placed in sharing.items() for team in placed]
    return [
        (team, str(int(label.split('-')[0]) + offset))
        for label, placed in sharing.items()
        for offset, team in enumerate(sorted(placed, key=seed_order.index))
    ]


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
