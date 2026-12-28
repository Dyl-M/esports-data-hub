"""A double-elimination bracket: each match's two slots, filled by a seed, a match's winner or a match's loser.

Built from Liquipedia's bracket data (LPDB `/match`): a match's `upperMatchId` is where its winner goes, and a match
lists the matches feeding it (`lowerMatchIds`, `loweredges`: which slot each fills); seeds are the opponents named in
the upper bracket (lower bracket names are teams that dropped there, once played). Where losers drop is not recorded,
only the lower bracket's open slots. A lower round with two open slots per match takes either one upper round of twice
as many matches (its losers side by side, as in the RLCS Opens' GSL groups) or two upper rounds of as many (the later
round's k-th loser against the earlier round's k-th from the end, as in the RLCS Kick-Off); a lower round with one open
slot per match takes the next upper round's losers in reverse order. A bracket may stop with several matches whose
winner goes nowhere (qualifiers, as in a GSL group): only the last upper round's losers may stay in place. Rounds and
matches are read from LPDB's match ids (`<bracket>_R02-M009`).
"""

# Standard library
import datetime as dt
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import chain
from typing import Any, Literal

# Third-party
from liquipydia import LiquipediaError, Match

# Local
from ..exceptions import DataSourceError
from ..lpdb import LPDB_MAX_PAGE_SIZE, STATUS_WALKOVERS, LpdbMatchClient, page_condition

BRACKET_FIELDS = 'match2id, match2opponents, match2bracketdata, winner, finished, date'
LOWER = 'lower'  # `bracketsection` of a lower bracket match
WINNER_INDEX = {'1': 0, '2': 1}  # LPDB `winner` -> index of the winning opponent

# === Model ===


@dataclass(frozen=True)
class Source:
    """Where a slot's team comes from.

    Attributes:
        kind: `seed` (a team placed before the event), `winner` or `loser` (of another match).
        value: The team's name for a seed, else the other match's id.
    """

    kind: Literal['seed', 'winner', 'loser']
    value: str


@dataclass(frozen=True)
class BracketMatch:
    """A match of the bracket.

    Attributes:
        match_id: LPDB's match id.
        lower: Whether it is in the lower bracket.
        slots: Where its two teams come from.
    """

    match_id: str
    lower: bool
    slots: tuple[Source, Source]


@dataclass(frozen=True)
class Result:
    """A played match, as Liquipedia records it.

    Attributes:
        teams: Both teams, in slot order.
        winner: The winning team.
        scores: Each team's score in slot order: games won, or its walkover status (`W`, `FF`...).
        played_on: The match's day (UTC), None when unknown.
    """

    teams: tuple[str, str]
    winner: str
    scores: tuple[str, str]
    played_on: dt.date | None = None


# === From LPDB ===


def fetch_bracket(client: LpdbMatchClient, wiki: str, page: str) -> list[Match]:
    """Return the matches of a bracket page, with their bracket data and opponents.

    Args:
        client: An open LPDB client.
        wiki: The Liquipedia wiki (`rocketleague`).
        page: The bracket's page.

    Returns:
        The matches.

    Raises:
        DataSourceError: If LPDB fails.
    """
    try:
        records = list(
            client.matches.paginate(
                wiki, conditions=page_condition(page), query=BRACKET_FIELDS, page_size=LPDB_MAX_PAGE_SIZE
            )
        )
    except LiquipediaError as error:
        raise DataSourceError(f'LPDB matches of {page} unavailable ({error})') from error
    return [Match.model_validate(record) for record in records]


def from_lpdb(matches: Iterable[Match]) -> tuple[BracketMatch, ...]:
    """Build a double-elimination bracket from its LPDB matches.

    Args:
        matches: Every match of the bracket, with `match2bracketdata` and `match2opponents`.

    Returns:
        The bracket's matches, in id order (which is play order).

    Raises:
        DataSourceError: If the lower bracket's open slots don't match the upper bracket's losers.
    """
    records = sorted(matches, key=_match_id)
    slots = {_match_id(match): _known_slots(match) for match in records}
    lower = {_match_id(match) for match in records if _bracket_data(match).get('bracketsection') == LOWER}
    terminal = {_match_id(match) for match in records if not _bracket_data(match).get('upperMatchId')}
    _drop_losers(slots, lower, terminal)
    return tuple(BracketMatch(match_id, match_id in lower, _filled(match_id, pair)) for match_id, pair in slots.items())


def hybrid_from_lpdb(matches: Iterable[Match]) -> tuple[BracketMatch, ...]:
    """Build an RLCS hybrid elimination bracket (the AFL Final Eight of the Opens and the Club Finale).

    Eight teams, as the rulebook sets them: the upper group (1 v 4, 2 v 3) sends its winners to the semifinals and its
    losers to the lower bracket quarterfinals; the lower group (5 v 8, 6 v 7) sends its winners to the quarterfinals and
    its losers out; single elimination from there. LPDB links the lower group's path but not the upper group's, so only
    the teams and the match ids come from it; the upper group's links follow the played Kick-Off Opens: upper match k's
    loser joins quarterfinal k, its winner the other quarterfinal's semifinal.

    Args:
        matches: Every match of the hybrid bracket, with `match2bracketdata` and `match2opponents`.

    Returns:
        The bracket's matches, in id order (which is play order).

    Raises:
        DataSourceError: If the matches aren't shaped as a hybrid bracket, or a group match has a slot no team fills.
    """
    records = {_match_id(match): match for match in matches}
    group, upper, quarterfinals, semifinals, final = _hybrid_roles(records)
    slots = {match_id: _filled(match_id, _seeded(records[match_id])) for match_id in (*group, *upper)}
    for index, quarterfinal in enumerate(quarterfinals):
        slots[quarterfinal] = (Source('loser', upper[index]), Source('winner', group[index]))
        slots[semifinals[index]] = (Source('winner', upper[1 - index]), Source('winner', quarterfinal))
    slots[final] = (Source('winner', semifinals[0]), Source('winner', semifinals[1]))
    return tuple(BracketMatch(match_id, match_id not in upper, slots[match_id]) for match_id in sorted(slots))


def hybrid_rounds(records: Mapping[str, Match]) -> tuple[list[str], list[str], list[str]]:
    """Return a hybrid bracket's first match ids by role: lower group, upper group, quarterfinals.

    The lower group is the lower bracket's matches nothing feeds, the upper group every match outside the lower
    bracket, the quarterfinals where the lower group's winners go (LPDB's winner links). Shapes are not checked.

    Args:
        records: The bracket's LPDB matches, by match id.

    Returns:
        The lower group's, the upper group's and the quarterfinals' match ids, each in id order (the quarterfinals
        in their lower group match's order).
    """
    upper = sorted(match_id for match_id in records if _bracket_data(records[match_id]).get('bracketsection') != LOWER)
    group = sorted(match_id for match_id in records if match_id not in upper and not _feeders(records[match_id]))
    return group, upper, [_following(records[match_id]) for match_id in group]


def _following(match: Match) -> str:
    """The match its winner goes to (`None` when LPDB records none)."""
    return str(_bracket_data(match).get('upperMatchId'))


def _hybrid_roles(records: dict[str, Match]) -> tuple[list[str], list[str], list[str], list[str], str]:
    """A hybrid bracket's match ids by role: lower group, upper group, quarterfinals, semifinals, final.

    The rest follow LPDB's winner links from the first rounds (`hybrid_rounds`).

    Raises:
        DataSourceError: If the matches aren't shaped as a hybrid bracket.
    """
    group, upper, quarterfinals = hybrid_rounds(records)
    following = {match_id: _following(match) for match_id, match in records.items()}
    semifinals = [following.get(match_id, '') for match_id in quarterfinals]
    finals = list(dict.fromkeys(following.get(match_id, '') for match_id in semifinals))
    roles = [*group, *upper, *quarterfinals, *semifinals, *finals]
    if [len(group), len(upper), len(finals)] != [2, 2, 1] or sorted(roles) != sorted(records):
        raise DataSourceError(f'Not a hybrid elimination bracket: {", ".join(sorted(records))}')
    return group, upper, quarterfinals, semifinals, finals[0]


def _feeders(match: Match) -> list[str]:
    """The matches whose winners LPDB sends into this one."""
    return _bracket_data(match).get('lowerMatchIds') or []


def _seeded(match: Match) -> list[Source | None]:
    """A match's two slots as the teams LPDB names in it; None where no team is named."""
    names = [*_names(match), None, None][:2]
    return [Source('seed', name) if name else None for name in names]


def _match_id(match: Match) -> str:
    """A match's id."""
    return str(match.match2id)


def _bracket_data(match: Match) -> dict[str, Any]:
    """A match's bracket data (empty when LPDB has none)."""
    return match.match2bracketdata or {}


def _known_slots(match: Match) -> list[Source | None]:
    """A match's slots known from LPDB: the winners its earlier matches send, then its seeded teams; None if open."""
    data = _bracket_data(match)
    feeders = _feeders(match)
    slots: list[Source | None] = [None, None]
    for edge in data.get('loweredges') or []:
        slots[edge['opponentIndex']] = Source('winner', feeders[edge['lowerMatchIndex']])
    for index, name in enumerate(_named(match)):
        if name and slots[index] is None:
            slots[index] = Source('seed', name)
    return slots


def _named(match: Match) -> list[str | None]:
    """The teams LPDB names in an upper bracket match (names in the lower bracket are teams that dropped there)."""
    return [] if _bracket_data(match).get('bracketsection') == LOWER else _names(match)


def _names(match: Match) -> list[str | None]:
    """The teams LPDB names in a match's slots, in slot order."""
    return [
        opponent.get('name') if isinstance(opponent, dict) else None for opponent in (match.match2opponents or [])[:2]
    ]


def round_of(match_id: str) -> str:
    """Return a match's round, from its LPDB id (`<bracket>_R02-M009` → `R02`).

    Args:
        match_id: The match's id.

    Returns:
        The round, shared by the upper and lower matches of that column.
    """
    return match_id.rpartition('_')[2].split('-')[0]


def _drop_losers(slots: dict[str, list[Source | None]], lower: set[str], terminal: set[str]) -> None:
    """Fill the lower bracket's open slots with the upper losers; only a last round going nowhere keeps its losers."""
    upper_rounds = _rounds(match_id for match_id in slots if match_id not in lower)
    open_rounds = _rounds(match_id for match_id in slots if match_id in lower and None in slots[match_id])
    for open_matches in open_rounds:
        if all(slots[match_id] == [None, None] for match_id in open_matches):
            _drop_into_empty(slots, open_matches, upper_rounds)
        else:
            dropping = _next(upper_rounds, len(open_matches), open_matches)
            for index, match_id in enumerate(reversed(open_matches)):
                slots[match_id][slots[match_id].index(None)] = Source('loser', dropping[index])
    if len(upper_rounds) > 1 or not terminal.issuperset(chain.from_iterable(upper_rounds)):
        raise DataSourceError(f'No lower bracket slot for the losers of {", ".join(upper_rounds[0])}')


def _drop_into_empty(
    slots: dict[str, list[Source | None]], open_matches: list[str], upper_rounds: list[list[str]]
) -> None:
    """Fill lower matches with both slots open: from one upper round, or crossing two of them."""
    size = len(open_matches)
    if upper_rounds and len(upper_rounds[0]) == 2 * size:  # one upper round's losers, side by side
        dropping = _next(upper_rounds, 2 * size, open_matches)
        firsts, seconds = dropping[::2], dropping[1::2]
    else:  # two upper rounds' losers cross: the later round's first, the earlier round's reversed
        seconds = _next(upper_rounds, size, open_matches)[::-1]
        firsts = _next(upper_rounds, size, open_matches)
    for index, match_id in enumerate(open_matches):
        slots[match_id] = [Source('loser', firsts[index]), Source('loser', seconds[index])]


def _rounds(match_ids: Iterable[str]) -> list[list[str]]:
    """Match ids grouped by round, rounds and matches in id order."""
    grouped: dict[str, list[str]] = {}
    for match_id in sorted(match_ids):
        grouped.setdefault(round_of(match_id), []).append(match_id)
    return list(grouped.values())


def _next(upper_rounds: list[list[str]], size: int, open_matches: list[str]) -> list[str]:
    """The next upper round, of `size` matches, whose losers drop into these lower matches."""
    if not upper_rounds or len(upper_rounds[0]) != size:
        raise DataSourceError(f'No upper round of {size} matches drops into {", ".join(open_matches)}')
    return upper_rounds.pop(0)


def _filled(match_id: str, pair: list[Source | None]) -> tuple[Source, Source]:
    """A match's two sources, every slot known."""
    first, second = pair
    if first is None or second is None:
        raise DataSourceError(f'Match {match_id} has a slot no team fills')
    return first, second


def results(matches: Iterable[Match]) -> dict[str, Result]:
    """Return the played matches' results: finished, with a winner and both teams named.

    Args:
        matches: The bracket's matches, with `winner`, `finished`, `date` and `match2opponents`.

    Returns:
        Each played match's result, by match id.
    """
    return {_match_id(match): result for match in matches if (result := _result(match)) is not None}


def _result(match: Match) -> Result | None:
    """A match's result once finished with a winner and both teams named; None otherwise."""
    names: list[str] = [str(name) for name in _names(match) if name]
    index = WINNER_INDEX.get(match.winner or '')
    if match.finished != 1 or index is None or len(names) != len(WINNER_INDEX):
        return None
    first, second = (match.match2opponents or [])[:2]
    played_on = match.date.date() if match.date else None
    return Result(
        (names[0], names[1]), winner=names[index], scores=(_score(first), _score(second)), played_on=played_on
    )


def _score(opponent: dict[str, Any]) -> str:
    """An opponent's score as Liquipedia shows it: games won, or its walkover status."""
    status = opponent.get('status')
    return str(status) if status in STATUS_WALKOVERS else str(opponent.get('score'))


def teams(bracket: Iterable[BracketMatch]) -> Iterator[str]:
    """Yield the bracket's seeded teams, in match order.

    Args:
        bracket: The bracket's matches.

    Yields:
        Each seeded team's name.
    """
    for match in bracket:
        yield from (slot.value for slot in match.slots if slot.kind == 'seed')


def layout_seeds(bracket: Iterable[BracketMatch]) -> list[str]:
    """Return the seeded teams by seed, read from the standard layout of a bracket seeded in its first round.

    The first round lists seed 1 against the last, then each pair where a bracket by seed puts it (for 8 teams: 1-8,
    4-5, 2-7, 3-6), as in the RLCS Opens' GSL groups. LPDB records no seed, so this is the only way to tell them.

    Args:
        bracket: The bracket's matches, in id order.

    Returns:
        The seeded teams, seed 1 first.

    Raises:
        DataSourceError: If the number of seeded teams isn't a power of two.
    """
    seeded = list(teams(bracket))
    order = [1]
    while len(order) < len(seeded):
        order = [seed for top in order for seed in (top, 2 * len(order) + 1 - top)]
    if len(order) != len(seeded):
        raise DataSourceError(f'{len(seeded)} seeded teams fit no bracket layout by seed')
    return [seeded[order.index(rank)] for rank in range(1, len(order) + 1)]
