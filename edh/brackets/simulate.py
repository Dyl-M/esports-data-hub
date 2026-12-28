"""Monte Carlo simulation of a double-elimination bracket: each team's chance of every final placement.

Each match's winner is drawn from the series chance the caller gives (so the model and the series length of each match
are the caller's); `with_results` keeps the matches already played. A team's placement follows from where it leaves the
bracket: the winners of the matches whose winner goes nowhere first (the champion, or the qualifiers of a bracket that
stops early, upper bracket first), then the losers eliminated, the latest round best. Teams leaving at the same stage
share a range of places, or split it by seed when the caller gives the seed order.

`predicted_path` plays the bracket once instead, every favorite winning: a single, consistent bracket to show, while
the placement shares say how likely each outcome is.
"""

# Standard library
import functools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

# Third-party
import numpy as np
import numpy.typing as npt

# Local
from ..exceptions import DataSourceError
from .bracket import BracketMatch, Result, Source, round_of, teams

SeriesChance = Callable[[str, str, BracketMatch], float]  # first team, second team, match → first team wins
EVEN = 0.5  # the predicted path advances the first team from this chance on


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
    check_order(bracket)
    labels = placements(bracket)
    seeded = list(teams(bracket))
    if seed_order is not None and sorted(seed_order) != sorted(seeded):
        raise DataSourceError(
            f'The seed order ({", ".join(seed_order)}) is not the bracket teams ({", ".join(seeded)})'
        )
    order = list(dict.fromkeys(labels.values())) if seed_order is None else [str(n) for n in range(1, len(labels) + 1)]
    counts = {team: dict.fromkeys(order, 0) for team in seeded}
    chance = functools.cache(series_chance)  # asked once per pair and match
    for row in np.random.default_rng(seed).random((samples, len(bracket))):
        winners, losers = play(bracket, chance, row)
        for team, label in placed(labels, winners, losers, seed_order):
            counts[team][label] += 1
    return {team: {label: count / samples for label, count in shares.items()} for team, shares in counts.items()}


def play(
    bracket: Sequence[BracketMatch], series_chance: SeriesChance, draws: Sequence[float] | npt.NDArray[np.float64]
) -> tuple[dict[str, str], dict[str, str]]:
    """Play the bracket once from one uniform draw per match.

    Args:
        bracket: The bracket's matches, in play order (each slot's source played before).
        series_chance: The chance that a match's first team wins it.
        draws: One draw in [0, 1) per match, in bracket order: the first team wins when it is below its chance.

    Returns:
        Each match's winner, then each match's loser, by match id.
    """
    winners: dict[str, str] = {}
    losers: dict[str, str] = {}
    for index, match in enumerate(bracket):
        first, second = (_team(slot, winners, losers) for slot in match.slots)
        won = draws[index] < series_chance(first, second, match)  # a 0 chance never wins, a 1 always does
        winners[match.match_id], losers[match.match_id] = (first, second) if won else (second, first)
    return winners, losers


def with_results(series_chance: SeriesChance, played: Mapping[str, Result]) -> SeriesChance:
    """Return a series chance that keeps the played matches' real winners and asks `series_chance` for the others.

    Args:
        series_chance: The chance of the matches still to play.
        played: The played matches' results, by match id (see `bracket.results`).

    Returns:
        A series chance of 1 or 0 for a played match, `series_chance`'s otherwise. It raises `DataSourceError` when a
        played match's winner is not one of the two teams the bracket puts there (e.g. a drop that went elsewhere).
    """

    def chance(first: str, second: str, match: BracketMatch) -> float:
        """The real outcome of a played match, else the given chance."""
        result = played.get(match.match_id)
        if result is None:
            return series_chance(first, second, match)
        if result.winner not in {first, second}:
            raise DataSourceError(
                f'{result.winner} won {match.match_id}, but the bracket puts {first} and {second} there'
            )
        return float(result.winner == first)

    return chance


@dataclass(frozen=True)
class Meeting:
    """A match of the predicted path: its two teams and the chance that the first one wins.

    Attributes:
        match: The bracket's match.
        first: The team of its first slot.
        second: The team of its second slot.
        chance: The chance that `first` wins (1 or 0 once played, with `with_results`).
    """

    match: BracketMatch
    first: str
    second: str
    chance: float

    @property
    def winner(self) -> str:
        """The favorite, who advances on the predicted path (the first team on an even chance)."""
        return self.first if self.chance >= EVEN else self.second

    @property
    def loser(self) -> str:
        """The other team."""
        return self.second if self.winner == self.first else self.first


def predicted_path(bracket: Sequence[BracketMatch], series_chance: SeriesChance) -> list[Meeting]:
    """Play the bracket once with every favorite winning: the most likely team in each match follows from the last.

    Args:
        bracket: The bracket's matches, in play order.
        series_chance: The chance that a match's first team wins it (`with_results` keeps the played matches).

    Returns:
        Each match's meeting, in play order.

    Raises:
        DataSourceError: If a slot waits for a match not played before it.
    """
    check_order(bracket)
    winners: dict[str, str] = {}
    losers: dict[str, str] = {}
    path = []
    for match in bracket:
        first, second = (_team(slot, winners, losers) for slot in match.slots)
        meeting = Meeting(match, first, second, series_chance(first, second, match))
        winners[match.match_id], losers[match.match_id] = meeting.winner, meeting.loser
        path.append(meeting)
    return path


def placed(
    labels: dict[Source, str], winners: dict[str, str], losers: dict[str, str], seed_order: Sequence[str] | None
) -> list[tuple[str, str]]:
    """Return each team's placement in one played bracket, shared places split by seed when a seed order is given.

    Args:
        labels: The bracket's placements (see `placements`).
        winners: Each match's winner, by match id (see `play`).
        losers: Each match's loser, by match id.
        seed_order: The teams by seed, best first; None keeps shared places shared.

    Returns:
        Each team with its placement (`1`, `5-6`, or `5` and `6` split by seed).
    """
    sharing: dict[str, list[str]] = {}
    for source, label in labels.items():
        sharing.setdefault(label, []).append(_team(source, winners, losers))
    if seed_order is None:
        return [(team, label) for label, leaving in sharing.items() for team in leaving]
    return [
        (team, str(int(label.split('-')[0]) + offset))
        for label, leaving in sharing.items()
        for offset, team in enumerate(sorted(leaving, key=seed_order.index))
    ]


def check_order(bracket: Sequence[BracketMatch]) -> None:
    """Check that every slot's source is played before it.

    Args:
        bracket: The bracket's matches, in play order.

    Raises:
        DataSourceError: If a slot waits for a match that isn't played before it.
    """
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
