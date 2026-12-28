"""The RLCS 2027 Club League Open from its GSL groups on: each team's chance of a Club League spot.

The two GSL groups (`from_lpdb`, places split by seed) feed a last stage whose shape, read from LPDB, sets the region's
spots: a 6-match hybrid bracket, with or without a tiebreaker match, or two matches between the groups' 3rd and 4th
places, with or without a third. LPDB doesn't record who meets whom in the last stage, so its pairings are the rules'.
Shapes, pairings and spots: [League Open](/_docs/brackets.md#league-open).
"""

# Standard library
import functools
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import accumulate, chain

# Third-party
import numpy as np
from liquipydia import Match

# Local
from ..exceptions import DataSourceError
from .bracket import BracketMatch, Source, from_lpdb, hybrid_rounds, layout_seeds, teams
from .simulate import SeriesChance, check_order, placed, placements, play

GSL_MATCHES = 10  # matches of a GSL group of 8
GROUPS = ('A', 'B')
UPPER_PAIRS = (('A1', 'B2'), ('B1', 'A2'))  # the hybrid's upper group, by group and place
LOWER_PAIRS = (('A3', 'B4'), ('B3', 'A4'))  # the hybrid's lower group, and the NA-style matches
STRAIGHT = ('1', '2')  # the GSL places qualifying straight when the last stage has no hybrid bracket
HYBRID_MATCHES = 6


@dataclass(frozen=True)
class LeagueOpen:
    """A Club League Open from its GSL groups on.

    Attributes:
        groups: The two GSL groups (A, then B), each in play order.
        straight: The GSL places that qualify straight (`1`, `2`), or none.
        last_stage: The last stage's matches in play order; its seeds are group places (`A1`, `B4`...).
    """

    groups: tuple[tuple[BracketMatch, ...], ...]
    straight: tuple[str, ...]
    last_stage: tuple[BracketMatch, ...]


def open_from_lpdb(matches: Iterable[Match]) -> LeagueOpen:
    """Build a Club League Open from the LPDB matches of its main page (GSL groups and last stage).

    Args:
        matches: The page's matches, with `match2bracketdata` and `match2opponents`; the GSL groups' teams named.

    Returns:
        The Open. Group A holds the first team LPDB names in the hybrid's first upper match (its 1st place, as in the
        played Kick-Off Opens), so played last-stage matches line up with the pairings; else the first group by id.

    Raises:
        DataSourceError: If the page doesn't hold two GSL groups and a known last stage, or a group lacks a team.
    """
    brackets: dict[str, list[Match]] = {}
    for match in matches:
        brackets.setdefault(str(match.match2id).rpartition('_')[0], []).append(match)
    group_ids = sorted(bracket_id for bracket_id, rows in brackets.items() if len(rows) == GSL_MATCHES)
    if len(group_ids) != len(GROUPS):
        raise DataSourceError(f'A Club League Open has 2 GSL groups, found {len(group_ids)}')
    groups = tuple(from_lpdb(brackets.pop(bracket_id)) for bracket_id in group_ids)
    last = [sorted(str(match.match2id) for match in rows) for rows in brackets.values()]
    sizes = sorted(map(len, last))
    if sizes in ([HYBRID_MATCHES], [1, HYBRID_MATCHES]):  # the largest bracket is the hybrid one
        records = {str(match.match2id): match for match in max(brackets.values(), key=len)}
        stage = _hybrid(records, [ids[0] for ids in last if len(ids) == 1])
        return LeagueOpen(_oriented(groups, records), (), stage)
    if sizes in ([2], [3]):  # a single bracket
        return LeagueOpen(groups, STRAIGHT, _qualification_matches(last[0]))
    raise DataSourceError(f'Unknown Club League Open last stage: {", ".join(sorted(brackets)) or "none"}')


def _hybrid(records: dict[str, Match], tiebreakers: list[str]) -> tuple[BracketMatch, ...]:
    """The 6-match hybrid bracket by its rules, then the tiebreaker between its quarterfinals' losers, if any.

    Raises:
        DataSourceError: If the bracket isn't shaped as the first two rounds of a hybrid elimination.
    """
    group, upper, quarterfinals = hybrid_rounds(records)
    if len(upper) != len(group) or sorted([*group, *upper, *quarterfinals]) != sorted(records):
        raise DataSourceError(f'Not the first rounds of a hybrid elimination: {", ".join(sorted(records))}')
    stage = [
        *map(_paired, group, LOWER_PAIRS),
        *map(_paired, upper, UPPER_PAIRS),
        *(
            BracketMatch(match_id, True, (Source('loser', upper[index]), Source('winner', group[index])))
            for index, match_id in enumerate(quarterfinals)
        ),
    ]
    return *stage, *(_losers(match_id, *quarterfinals) for match_id in tiebreakers)


def _oriented(
    groups: tuple[tuple[BracketMatch, ...], ...], records: dict[str, Match]
) -> tuple[tuple[BracketMatch, ...], ...]:
    """The groups with group A first: the group of the first team named in the hybrid's first upper match."""
    _, upper, _ = hybrid_rounds(records)
    leader = (records[upper[0]].match2opponents or [{}])[0].get('name')
    return groups[::-1] if leader in set(teams(groups[1])) else groups


def _qualification_matches(match_ids: list[str]) -> tuple[BracketMatch, ...]:
    """Two matches between the groups' 3rd and 4th places, then a tiebreaker between their losers when a 3rd exists."""
    first, second, *tiebreaker = match_ids
    pairs = (_paired(first, LOWER_PAIRS[0]), _paired(second, LOWER_PAIRS[1]))
    return *pairs, *(_losers(match_id, first, second) for match_id in tiebreaker)


def _paired(match_id: str, pair: tuple[str, str]) -> BracketMatch:
    """A match between two group places."""
    return BracketMatch(match_id, False, (Source('seed', pair[0]), Source('seed', pair[1])))


def _losers(match_id: str, first: str, second: str) -> BracketMatch:
    """A tiebreaker match between the losers of two matches."""
    return BracketMatch(match_id, True, (Source('loser', first), Source('loser', second)))


def simulate_open(
    league_open: LeagueOpen, series_chance: SeriesChance, samples: int, seed: int = 0
) -> dict[str, float]:
    """Play the Open from its GSL groups many times and return each team's chance of a Club League spot.

    Args:
        league_open: The Open (see `open_from_lpdb`).
        series_chance: The chance that a match's first team wins it, given both teams and the match (GSL groups' and
            last stage's match ids differ, so the series length per stage is the caller's).
        samples: Opens played.
        seed: Seed of the random draws (the same seed, the same chances).

    Returns:
        For each team of the GSL groups, its share of samples ending with a Club League spot.

    Raises:
        DataSourceError: If a slot waits for a match not played before it.
    """
    groups, stage = league_open.groups, league_open.last_stage
    for bracket in (*groups, stage):
        check_order(bracket)
    chance = functools.cache(series_chance)  # asked once per pair and match
    labels = [placements(group) for group in groups]
    orders = [layout_seeds(group) for group in groups]
    referenced = {slot for match in stage for slot in match.slots}
    qualifying = [match.match_id for match in stage if Source('winner', match.match_id) not in referenced]
    counts = dict.fromkeys(chain.from_iterable(teams(group) for group in groups), 0)
    widths = [len(group) for group in groups]
    bounds = list(accumulate(widths))  # each group's draws, then the last stage's
    for row in np.random.default_rng(seed).random((samples, sum(widths) + len(stage))):
        *group_draws, stage_draws = np.split(row, bounds)
        places: dict[str, str] = {}
        for index, draws in enumerate(group_draws):
            winners, losers = play(groups[index], chance, draws)
            name, label, order = GROUPS[index], labels[index], orders[index]
            places |= {f'{name}{place}': team for team, place in placed(label, winners, losers, order)}
        winners, _ = play(_seated(stage, places), chance, stage_draws)
        straight = [places[f'{name}{place}'] for name in GROUPS for place in league_open.straight]
        for team in (*straight, *(winners[match_id] for match_id in qualifying)):
            counts[team] += 1
    return {team: count / samples for team, count in counts.items()}


def _seated(stage: Sequence[BracketMatch], places: dict[str, str]) -> tuple[BracketMatch, ...]:
    """The last stage with each group place replaced by the team holding it."""

    def seat(slot: Source) -> Source:
        """The slot's team when it is a group place, else the slot as is."""
        return Source('seed', places[slot.value]) if slot.kind == 'seed' else slot

    return tuple(
        BracketMatch(match.match_id, match.lower, (seat(match.slots[0]), seat(match.slots[1]))) for match in stage
    )
