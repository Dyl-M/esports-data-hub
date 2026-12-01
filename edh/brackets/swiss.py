"""Swiss stage of 16 teams (3 wins advance, 3 losses are out): pairings, standings and Monte Carlo simulation.

The rules are the RLCS Club Championship's (Open and Finale Swiss stages), checked against the Kick-Off Opens' played
groups on Liquipedia: round 1 pits seed k against seed k + 8; later rounds pair teams with the same record, sorted by
Buchholz score then seed, the first against the last, without rematches. The Buchholz score is the sum of the
opponents' match wins minus losses. Final standings rank on record, game difference, Buchholz score, then seed.
Other Swiss formats (sizes, thresholds, draws, tiebreakers) are not covered.
"""

# Standard library
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import accumulate

# Third-party
import numpy as np

# Local
from ..exceptions import DataSourceError

TEAMS = 16
WINS_TO_ADVANCE = 3
LOSSES_TO_EXIT = 3
MATCHES = 33  # 8 + 8 + 8 + 6 + 3: every round's record pools have a fixed size with 16 teams

Score = tuple[int, int]  # games won by the first team, by the second
SeriesScores = Callable[[str, str, int], Mapping[Score, float]]  # first team, second team, round → final scores


@dataclass(frozen=True)
class SwissResult:
    """A played Swiss series.

    Attributes:
        first: Team listed first.
        second: Team listed second.
        score: Games won by the first team, then by the second.
    """

    first: str
    second: str
    score: Score


@dataclass(frozen=True)
class SwissShares:
    """Each team's share of every final record and place.

    Attributes:
        records: By team, the share of each record (`3-0`, `3-1`, `3-2`, `2-3`, `1-3`, `0-3`): the first three advance.
        places: By team, the share of each final place (`1` to `16`).
    """

    records: dict[str, dict[str, float]]
    places: dict[str, dict[str, float]]


class _Table:
    """Records, opponents and game difference of each team, from the results played so far."""

    def __init__(self, seeds: Sequence[str], results: Sequence[SwissResult]) -> None:
        """Tally the results.

        Args:
            seeds: Teams by seed, best first.
            results: Series played, in any order.
        """
        self.seed = {team: index for index, team in enumerate(seeds)}
        self.wins = dict.fromkeys(seeds, 0)
        self.losses = dict.fromkeys(seeds, 0)
        self.games: Counter[str] = Counter()
        self.opponents: dict[str, list[str]] = {team: [] for team in seeds}
        for result in results:
            self.add(result)

    def add(self, result: SwissResult) -> None:
        """Count one series.

        Raises:
            DataSourceError: If the series has no winner (a tied score, e.g. one not played yet).
        """
        won, lost = result.score
        if won == lost:
            raise DataSourceError(f'Swiss series {result.first} vs {result.second} has no winner ({won}-{lost})')
        (_, winner), (_, loser) = sorted(((won, result.first), (lost, result.second)), reverse=True)
        self.wins[winner] += 1
        self.losses[loser] += 1
        self.games[result.first] += won - lost
        self.games[result.second] += lost - won
        self.opponents[result.first].append(result.second)
        self.opponents[result.second].append(result.first)

    def buchholz(self, team: str) -> int:
        """Sum of the team's opponents' wins minus losses."""
        return sum(self.wins[opponent] - self.losses[opponent] for opponent in self.opponents[team])

    def playing(self, team: str) -> bool:
        """Whether the team has neither advanced nor been eliminated."""
        return self.wins[team] < WINS_TO_ADVANCE and self.losses[team] < LOSSES_TO_EXIT


def pair_round(seeds: Sequence[str], results: Sequence[SwissResult]) -> list[tuple[str, str]]:
    """Return the next round's series, given the results so far.

    Args:
        seeds: The 16 teams by seed, best first.
        results: Every series played so far (none before round 1).

    Returns:
        The series of the next round, each with the better-ranked team first; empty once the stage is over.

    Raises:
        DataSourceError: If there aren't 16 distinct seeds.
    """
    _check_seeds(seeds)
    table = _Table(seeds, results)
    return _pairs(table)


def standings(seeds: Sequence[str], results: Sequence[SwissResult]) -> list[str]:
    """Return the teams by final place: record, game difference, Buchholz score, then seed.

    Args:
        seeds: The 16 teams by seed, best first.
        results: Every series of the stage.

    Returns:
        The teams, first place first.

    Raises:
        DataSourceError: If there aren't 16 distinct seeds.
    """
    _check_seeds(seeds)
    return _ranked(_Table(seeds, results))


def simulate_swiss(seeds: Sequence[str], series_scores: SeriesScores, samples: int, seed: int = 0) -> SwissShares:
    """Play the stage many times and return each team's share of every final record and place.

    Args:
        seeds: The 16 teams by seed, best first.
        series_scores: The chance of each final score of a series, given both teams and the round (from 1).
        samples: Stages played.
        seed: Seed of the random draws (the same seed, the same shares).

    Returns:
        Each team's share of every record and place.

    Raises:
        DataSourceError: If there aren't 16 distinct seeds.
    """
    _check_seeds(seeds)
    record_labels = [f'{WINS_TO_ADVANCE}-{losses}' for losses in range(LOSSES_TO_EXIT)]
    record_labels += [f'{wins}-{LOSSES_TO_EXIT}' for wins in reversed(range(WINS_TO_ADVANCE))]
    records = {team: dict.fromkeys(record_labels, 0) for team in seeds}
    places = {team: dict.fromkeys(map(str, range(1, TEAMS + 1)), 0) for team in seeds}
    cumulative: dict[tuple[str, str, int], tuple[list[Score], list[float]]] = {}
    draws = np.random.default_rng(seed).random((samples, MATCHES))
    for row in draws:
        table = _Table(seeds, [])
        index = 0
        stage_round = 1
        while pairs := _pairs(table):
            for first, second in pairs:
                key = (first, second, stage_round)
                if key not in cumulative:
                    distribution = series_scores(first, second, stage_round)
                    cumulative[key] = (list(distribution), list(accumulate(distribution.values())))
                scores, bounds = cumulative[key]
                table.add(SwissResult(first, second, _draw(scores, bounds, row[index])))
                index += 1
            stage_round += 1
        for place, team in enumerate(_ranked(table), start=1):
            records[team][f'{table.wins[team]}-{table.losses[team]}'] += 1
            places[team][str(place)] += 1
    return SwissShares(_shares(records, samples), _shares(places, samples))


def _check_seeds(seeds: Sequence[str]) -> None:
    """Fail unless there are 16 distinct seeds."""
    if len(set(seeds)) != TEAMS or len(seeds) != TEAMS:
        raise DataSourceError(f'A Swiss stage needs {TEAMS} distinct seeds, got {len(seeds)}: {", ".join(seeds)}')


def _pairs(table: _Table) -> list[tuple[str, str]]:
    """The next round's series: seed k against k + 8 first, then by record pool."""
    if not any(table.opponents.values()):
        half = TEAMS // 2
        teams = list(table.seed)
        return [(first, teams[index]) for index, first in enumerate(teams[:half], start=half)]
    pools: dict[tuple[int, int], list[str]] = {}
    for team in table.seed:
        if table.playing(team):
            pools.setdefault((table.wins[team], table.losses[team]), []).append(team)
    pairs: list[tuple[str, str]] = []
    for pool in pools.values():
        pool.sort(key=lambda member: (-table.buchholz(member), table.seed[member]))
        pool_pairs = _pair_pool(pool, table.opponents)
        if pool_pairs is None:
            pool_pairs = [(pool[index], pool[-1 - index]) for index in range(len(pool) // 2)]
        pairs += pool_pairs
    return pairs


def _pair_pool(pool: list[str], opponents: Mapping[str, list[str]]) -> list[tuple[str, str]] | None:
    """Pair the first team with the last it hasn't met, and so on; None when no pairing avoids every rematch."""
    if not pool:
        return []
    top, rest = pool[0], pool[1:]
    for candidate in reversed(rest):
        if candidate in opponents[top]:
            continue
        others = _pair_pool([team for team in rest if team != candidate], opponents)
        if others is not None:
            return [(top, candidate), *others]
    return None


def _ranked(table: _Table) -> list[str]:
    """The teams by record, game difference, Buchholz score, then seed."""
    return sorted(
        table.seed,
        key=lambda team: (
            table.losses[team] - table.wins[team],
            -table.games[team],
            -table.buchholz(team),
            table.seed[team],
        ),
    )


def _draw(scores: list[Score], bounds: list[float], draw: float) -> Score:
    """The score whose cumulative range holds the draw (the last one if rounding leaves the draw above every bound)."""
    return scores[min(bisect_right(bounds, draw), len(scores) - 1)]


def _shares(counts: dict[str, dict[str, int]], samples: int) -> dict[str, dict[str, float]]:
    """Counts divided by the number of stages played."""
    return {team: {label: count / samples for label, count in row.items()} for team, row in counts.items()}
