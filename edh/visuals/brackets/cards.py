"""A bracket's visual: the predicted bracket.

It draws the whole bracket as Liquipedia does (`layout`), each match with the teams the predicted path puts there
(`predicted_path`: every favorite wins) and each side's chance to win that series; played matches show their score.
It shares the outlook card's look (`edh.visuals.cards`: theme, brand, logos); the template in `templates/` is public.
"""

# Standard library
import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

# Local
from ...brackets.bracket import Result
from ...brackets.simulate import Meeting
from ..cards import BrandContext, brand_context, card_logo, render_template
from ..constants import DATA_CREDIT, GAME_NAMES
from ..export import export_pages
from ..models import CardLogo, Logos, Theme
from .layout import Canvas, Heading, layout

TEMPLATES_DIR = Path(__file__).parent / 'templates'
BRACKET_TEMPLATE = 'bracket.html.j2'
BRACKET_PNG = 'bracket.png'
BRACKET_CANVAS = Canvas(
    width=2560,
    height=1440,
    side=56,
    top=250,
    bottom=125,
    box_width=250,
    row_height=27,
    heading_height=34,
    section_gap=30,
)


@dataclass(frozen=True)
class BracketOutlook:
    """A bracket's outlook: the predicted path.

    Attributes:
        path: Each match of the predicted path, in play order (`predicted_path`).
        played: The played matches' results, by match id (`results`).
    """

    path: Sequence[Meeting]
    played: Mapping[str, Result]

    @property
    def remaining(self) -> int:
        """Matches left to play."""
        return sum(meeting.match.match_id not in self.played for meeting in self.path)


@dataclass(frozen=True)
class CardInfo:
    """What the cards say about the event, beyond its outlook.

    Attributes:
        event: The event's name (`Club Kick-Off`).
        season: The circuit or season shown above it (`RLCS 2027`).
        wiki: The Liquipedia wiki, for the game's name.
        format_rule: The format in a few words (`Double elimination · Bo5 to UB QF / LB R2, Bo7 after`).
        method_note: The model behind the series chances, for the footer.
        as_of: Date shown on the cards.
        organizers: The organizers, the data's source.
        theme: The colors.
        logos: The competition logo and the teams' logos (all optional).
    """

    event: str
    season: str
    wiki: str
    format_rule: str
    method_note: str
    as_of: dt.date
    organizers: tuple[str, ...] = ()
    theme: Theme = field(default_factory=Theme)
    logos: Logos = field(default_factory=Logos)


@dataclass(frozen=True)
class Side:
    """One team of a match on the predicted bracket.

    Attributes:
        team: Team name.
        label: Its score once played, else its chance to win the series (`61%`).
        favorite: Whether it advances on the predicted path (or won).
        heat: Its chance to win, for the fill color.
        logo: Team logo as a data URI, None when unknown.
    """

    team: str
    label: str
    favorite: bool
    heat: float
    logo: str | None


@dataclass(frozen=True)
class MatchBox:
    """A match on the predicted bracket.

    Attributes:
        x: Left edge, in pixels.
        y: Top edge, in pixels.
        sides: Both teams, in slot order.
    """

    x: float
    y: float
    sides: tuple[Side, Side]


class HeaderContext(TypedDict):
    """Values the card shows around its body."""

    brand: BrandContext
    width: int
    height: int
    theme: Theme
    eyebrow: str
    event: str
    remaining: int
    format_rule: str
    method_note: str
    organizers: str
    credit: str
    event_logo: CardLogo | None


class BracketContext(TypedDict):
    """Values the predicted bracket displays (see `bracket_context`); its header's are read by their own names."""

    header: HeaderContext
    box_width: float
    row_height: float
    boxes: list[MatchBox]
    headings: list[Heading]
    links: list[str]


def bracket_context(outlook: BracketOutlook, info: CardInfo) -> BracketContext:
    """Build the values the predicted bracket displays.

    Args:
        outlook: The bracket's outlook.
        info: The event.

    Returns:
        The template context.

    Raises:
        VisualError: If the bracket has no match, or a brand file is missing.
    """
    drawing = layout([meeting.match for meeting in outlook.path], BRACKET_CANVAS)
    boxes = []
    for meeting in outlook.path:
        left, center = drawing.boxes[meeting.match.match_id]
        result = outlook.played.get(meeting.match.match_id)
        labels = result.scores if result else _series_labels(meeting.chance)
        first, second = (
            _side(team, chance, meeting.winner == team, label, info)
            for team, chance, label in (
                (meeting.first, meeting.chance, labels[0]),
                (meeting.second, 1 - meeting.chance, labels[1]),
            )
        )
        boxes.append(MatchBox(left, center - BRACKET_CANVAS.row_height, (first, second)))
    return {
        'header': _header(info, outlook, (BRACKET_CANVAS.width, BRACKET_CANVAS.height)),
        'box_width': BRACKET_CANVAS.box_width,
        'row_height': BRACKET_CANVAS.row_height,
        'boxes': boxes,
        'headings': drawing.headings,
        'links': drawing.links,
    }


def render_bracket(outlook: BracketOutlook, info: CardInfo) -> str:
    """Render the predicted bracket as a standalone HTML page (`BRACKET_CANVAS` sized).

    Args:
        outlook: The bracket's outlook.
        info: The event.

    Returns:
        The HTML page.

    Raises:
        VisualError: If the bracket cannot be drawn or its template is missing.
    """
    context = bracket_context(outlook, info)
    return render_template(TEMPLATES_DIR, BRACKET_TEMPLATE, context['header']['brand'], context['header'], context)


def export_bracket_cards(outlook: BracketOutlook, info: CardInfo, folder: Path) -> list[Path]:
    """Render the predicted bracket to a PNG file.

    Args:
        outlook: The bracket's outlook.
        info: The event.
        folder: Target folder (created if needed): `bracket.png`.

    Returns:
        The PNG path.

    Raises:
        VisualError: If the bracket cannot be drawn (checked before the browser starts), or the browser fails.
    """
    pages = {BRACKET_PNG: (render_bracket(outlook, info), (BRACKET_CANVAS.width, BRACKET_CANVAS.height))}
    return export_pages(pages, folder)


def _header(info: CardInfo, outlook: BracketOutlook, size: tuple[int, int]) -> HeaderContext:
    """The values the card shows around its body."""
    width, height = size
    return {
        'brand': brand_context(info.theme),
        'width': width,
        'height': height,
        'theme': info.theme,
        'eyebrow': f'{GAME_NAMES.get(info.wiki, info.wiki)} · {info.season} · {info.as_of.day} {info.as_of:%b %Y}',
        'event': info.event,
        'remaining': outlook.remaining,
        'format_rule': info.format_rule,
        'method_note': info.method_note,
        'organizers': ', '.join(info.organizers),
        'credit': DATA_CREDIT,
        'event_logo': card_logo(info.logos.event),
    }


def _side(team: str, chance: float, favorite: bool, label: str, info: CardInfo) -> Side:
    """One team of a match, with its score once played, else its chance to win the series."""
    logo = card_logo(info.logos.teams.get(team))
    return Side(team, label, favorite, round(chance, 3), logo.uri if logo else None)


def _series_labels(chance: float) -> tuple[str, str]:
    """Both sides' series chances as whole percentages adding up to 100, 0% and 100% kept for certain outcomes."""
    percent = round(chance * 100)
    certain = chance in {0, 1}
    return _percent_label(percent, certain=certain), _percent_label(100 - percent, certain=certain)


def _percent_label(percent: int, *, certain: bool) -> str:
    """A whole percentage, `>99%` / `<1%` when it rounds to 100 / 0 without being certain."""
    if not certain and percent == 100:
        return '>99%'
    if not certain and percent == 0:
        return '<1%'
    return f'{percent}%'
