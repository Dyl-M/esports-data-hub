"""Where each match of a bracket is drawn, as Liquipedia lays it out.

Columns follow the rounds of the match ids (`_R02-M009`), shared by the upper and lower bracket. Each section (upper,
then lower) is a block: its round with the most matches is spread evenly, later rounds sit between the matches whose
winners they receive, earlier rounds level with the match their winner goes to. The grand final (an upper match fed by
the lower bracket's winner) sits between both brackets' finals. Lines join each match to where its winner goes; losers'
drops are not drawn, as on Liquipedia.
"""

# Standard library
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

# Local
from ...brackets.bracket import BracketMatch, round_of
from ...exceptions import VisualError

ROUND_NAMES = {1: 'Final', 2: 'Semifinals', 3: 'Quarterfinals'}  # by rounds left in the section, the last one first
LINK_ELBOW = 14  # px left of a match where the line from its feeder turns


@dataclass(frozen=True)
class Canvas:
    """The page a bracket is drawn on, in pixels.

    Attributes:
        width: Page width.
        height: Page height.
        side: Margin left and right.
        top: Where the first section's headings start.
        bottom: Margin below the last section (room for the footer).
        box_width: Width of a match.
        row_height: Height of one team's row (a match is two rows).
        heading_height: Height of a section's round headings.
        section_gap: Space between the upper and lower sections.
    """

    width: int
    height: int
    side: float
    top: float
    bottom: float
    box_width: float
    row_height: float
    heading_height: float
    section_gap: float


@dataclass(frozen=True)
class Heading:
    """A round's name above its column.

    Attributes:
        x: Left edge, in pixels.
        y: Top edge, in pixels.
        text: `Upper Bracket Round 1`, `Lower Bracket Final`, `Grand Final`...
    """

    x: float
    y: float
    text: str


@dataclass(frozen=True)
class Layout:
    """A bracket's drawing.

    Attributes:
        boxes: Each match's left edge and vertical center, in pixels, by match id.
        headings: The rounds' names.
        links: SVG paths (`d`) from each match to the slot its winner fills.
    """

    boxes: dict[str, tuple[float, float]]
    headings: list[Heading]
    links: list[str]


def layout(bracket: Sequence[BracketMatch], canvas: Canvas) -> Layout:
    """Place every match of a bracket on the canvas.

    Args:
        bracket: The bracket's matches, in play order.
        canvas: The page.

    Returns:
        The boxes, headings and links.

    Raises:
        VisualError: If the bracket has no match.
    """
    if not bracket:
        raise VisualError('An empty bracket cannot be drawn')
    grand, sections = _split(bracket)
    x = _columns(bracket, canvas)
    pitch = _pitch(sections, canvas)
    y: dict[str, float] = {}
    headings = []
    top = canvas.top
    for section in sections:
        y |= _section_centers(section, top + canvas.heading_height, pitch)
        headings += _headings(section, x, top)
        top += canvas.heading_height + pitch * _widest(section) + canvas.section_gap
    for match in grand:
        feeders = _winner_feeders(match)
        y[match.match_id] = sum(y[feeder] for feeder in feeders) / len(feeders)
        headings.append(Heading(x[match.match_id], canvas.top, 'Grand Final'))
    boxes = {match.match_id: (x[match.match_id], y[match.match_id]) for match in bracket}
    return Layout(boxes, headings, _links(bracket, boxes, canvas))


def _split(bracket: Sequence[BracketMatch]) -> tuple[list[BracketMatch], list[list[BracketMatch]]]:
    """The grand final(s), apart, and the sections that have matches: the upper bracket, then the lower one."""
    lower = {match.match_id for match in bracket if match.lower}
    grand = [match for match in bracket if not match.lower and set(_winner_feeders(match)) & lower]
    upper = [match for match in bracket if not match.lower and match not in grand]
    return grand, [section for section in (upper, [match for match in bracket if match.lower]) if section]


def _columns(bracket: Sequence[BracketMatch], canvas: Canvas) -> dict[str, float]:
    """Each match's left edge: one column per round, spread over the canvas's width."""
    rounds = sorted({round_of(match.match_id) for match in bracket})
    width = (canvas.width - 2 * canvas.side - canvas.box_width) / max(len(rounds) - 1, 1)
    return {match.match_id: canvas.side + width * rounds.index(round_of(match.match_id)) for match in bracket}


def _pitch(sections: list[list[BracketMatch]], canvas: Canvas) -> float:
    """Vertical room per match, so the widest round of every section fits between the top and the bottom."""
    room = canvas.height - canvas.top - canvas.bottom
    room -= len(sections) * canvas.heading_height + (len(sections) - 1) * canvas.section_gap
    return room / sum(_widest(section) for section in sections)


def _widest(section: list[BracketMatch]) -> int:
    """The number of matches of the section's widest round."""
    return max(Counter(round_of(match.match_id) for match in section).values())


def _section_centers(section: list[BracketMatch], top: float, pitch: float) -> dict[str, float]:
    """Each match's vertical center: the widest round evenly, later rounds between their feeders, earlier ones level."""
    by_round: dict[str, list[BracketMatch]] = {}
    for match in section:
        by_round.setdefault(round_of(match.match_id), []).append(match)
    order = sorted(by_round)
    widest = order.index(max(order, key=lambda each: len(by_round[each])))  # the first round with the most matches
    targets = {feeder: match.match_id for match in section for feeder in _winner_feeders(match)}
    y: dict[str, float] = {}
    for name in order[widest:]:  # the widest round (nothing placed yet), then later rounds between their feeders
        _place(y, by_round[name], _winner_feeders, (top, pitch))
    for name in reversed(order[:widest]):  # earlier rounds, from the widest back: level with where their winner goes
        _place(y, by_round[name], lambda earlier: [targets.get(earlier.match_id, '')], (top, pitch))
    return y


def _place(
    y: dict[str, float],
    matches: list[BracketMatch],
    linked: Callable[[BracketMatch], list[str]],
    spread: tuple[float, float],
) -> None:
    """Center each match on the matches it is linked to, once placed; else spread evenly from `spread` (top, pitch)."""
    top, pitch = spread
    for index, match in enumerate(matches):
        placed = [y[other] for other in linked(match) if other in y]
        y[match.match_id] = sum(placed) / len(placed) if placed else top + pitch * (index + 0.5)


def _headings(section: list[BracketMatch], x: dict[str, float], top: float) -> list[Heading]:
    """The section's round names: `Final`, `Semifinals`, `Quarterfinals` from the end, `Round k` before."""
    side = 'Lower' if section[0].lower else 'Upper'
    first_of_round: dict[str, str] = {}
    for match in section:
        first_of_round.setdefault(round_of(match.match_id), match.match_id)
    names = sorted(first_of_round)
    return [
        Heading(
            x[first_of_round[name]], top, f'{side} Bracket {ROUND_NAMES.get(len(names) - index, f"Round {index + 1}")}'
        )
        for index, name in enumerate(names)
    ]


def _links(bracket: Sequence[BracketMatch], boxes: dict[str, tuple[float, float]], canvas: Canvas) -> list[str]:
    """SVG paths from each match's right edge to the slot its winner fills, turning just left of that match."""
    links = []
    for match in bracket:
        left, center = boxes[match.match_id]
        for index, slot in enumerate(match.slots):
            if slot.kind == 'winner':
                feeder_left, feeder_center = boxes[slot.value]
                slot_center = center + (index - 0.5) * canvas.row_height
                elbow = left - LINK_ELBOW
                start = feeder_left + canvas.box_width
                links.append(f'M{start:.1f},{feeder_center:.1f} H{elbow:.1f} V{slot_center:.1f} H{left:.1f}')
    return links


def _winner_feeders(match: BracketMatch) -> list[str]:
    """The matches whose winners play this one."""
    return [slot.value for slot in match.slots if slot.kind == 'winner']
