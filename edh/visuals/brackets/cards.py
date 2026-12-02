"""A bracket's two visuals: the placement card and the predicted bracket.

The placement card gives each team's share of every final place (from `simulate`), one row per team in order of
expected place, the most likely place outlined; it comes in the social formats (`CARD_FORMATS`), landscape in two
columns. The predicted bracket draws the whole bracket as Liquipedia does (`layout`), each match with the teams the
predicted path puts there (`predicted_path`: every favorite wins) and each side's chance to win that series; played
matches show their score. One upset changes everything after it on the predicted bracket, while the placement card
weighs every outcome.

Both share the outlook card's look (`edh.visuals.cards`: theme, brand, logos); the templates in `templates/` are public.
"""

# Standard library
import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

# Local
from ...brackets.bracket import Result
from ...brackets.simulate import Meeting, expected_places
from ...exceptions import VisualError
from ..cards import BrandContext, brand_context, card_logo, format_share, render_template
from ..constants import CARD_FORMATS, CARD_PNG, DATA_CREDIT, GAME_NAMES, HEAT_FULL_SHARE, LOW_SHARE
from ..export import export_pages
from ..models import CardLogo, Logos, Theme
from .layout import Canvas, Heading, layout

TEMPLATES_DIR = Path(__file__).parent / 'templates'
PLACEMENTS_TEMPLATE = 'placements.html.j2'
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
SPLIT_FORMATS = frozenset({'landscape'})  # formats showing the teams in two columns


@dataclass(frozen=True)
class BracketOutlook:
    """A bracket's outlook: the simulated placements and the predicted path.

    Attributes:
        shares: Each team's share of each placement (`simulate`).
        path: Each match of the predicted path, in play order (`predicted_path`).
        played: The played matches' results, by match id (`results`).
        samples: Brackets simulated for `shares`.
    """

    shares: Mapping[str, Mapping[str, float]]
    path: Sequence[Meeting]
    played: Mapping[str, Result]
    samples: int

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
class PlaceCell:
    """One placement of a team's strip.

    Attributes:
        label: Share as a percentage without the sign (`66.4`, `-` for 0).
        low: Whether the share is below `LOW_SHARE` (dimmed).
        heat: Color intensity, 0 (surface) to 1 (full heat).
        likely: Whether it is the team's most likely placement (outlined).
    """

    label: str
    low: bool
    heat: float
    likely: bool


@dataclass(frozen=True)
class PlacementRow:
    """One team row of the placement card.

    Attributes:
        position: Rank by expected place.
        team: Team name.
        expected: Expected place, one decimal.
        cells: Placement strip, best placement first.
        logo: Team logo watermark, None when unknown.
    """

    position: int
    team: str
    expected: str
    cells: tuple[PlaceCell, ...]
    logo: CardLogo | None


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
    """Values both cards show around their body."""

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


class PlacementsContext(TypedDict):
    """Values the placement card displays (see `placements_context`); its header's are read by their own names."""

    header: HeaderContext
    format: str
    simulations: str
    labels: list[str]
    columns: list[list[PlacementRow]]


class BracketContext(TypedDict):
    """Values the predicted bracket displays (see `bracket_context`); its header's are read by their own names."""

    header: HeaderContext
    box_width: float
    row_height: float
    boxes: list[MatchBox]
    headings: list[Heading]
    links: list[str]


def placements_context(outlook: BracketOutlook, info: CardInfo, fmt: str) -> PlacementsContext:
    """Build the values the placement card displays.

    Args:
        outlook: The bracket's outlook.
        info: The event.
        fmt: Card format, a key of `CARD_FORMATS`.

    Returns:
        The template context.

    Raises:
        VisualError: If the format is unknown, the outlook has no team, or a brand file is missing.
    """
    if fmt not in CARD_FORMATS:
        raise VisualError(f'Unknown card format {fmt!r} (formats: {", ".join(CARD_FORMATS)})')
    if not outlook.shares:
        raise VisualError('A bracket outlook without teams cannot make a card')
    expected = expected_places(outlook.shares)
    order = sorted(outlook.shares, key=lambda team: (expected[team], team))
    rows = [
        _placement_row(position, team, outlook.shares[team], expected[team], info)
        for position, team in enumerate(order, start=1)
    ]
    half = (len(rows) + 1) // 2  # the first column takes the odd row
    return {
        'header': _header(info, outlook, CARD_FORMATS[fmt]),
        'format': fmt,
        'simulations': f'{outlook.samples:,}',
        'labels': list(outlook.shares[order[0]]),
        'columns': [rows[:half], rows[half:]] if fmt in SPLIT_FORMATS else [rows],
    }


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


def render_placements(outlook: BracketOutlook, info: CardInfo, fmt: str) -> str:
    """Render the placement card as a standalone HTML page sized to the format.

    Args:
        outlook: The bracket's outlook.
        info: The event.
        fmt: Card format, a key of `CARD_FORMATS`.

    Returns:
        The HTML page.

    Raises:
        VisualError: If the card cannot be built or its template is missing.
    """
    context = placements_context(outlook, info, fmt)
    return _render(PLACEMENTS_TEMPLATE, context['header'], context)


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
    return _render(BRACKET_TEMPLATE, context['header'], context)


def export_bracket_cards(outlook: BracketOutlook, info: CardInfo, folder: Path) -> list[Path]:
    """Render the placement card in every format and the predicted bracket to PNG files.

    Args:
        outlook: The bracket's outlook.
        info: The event.
        folder: Target folder (created if needed): `card_<format>.png` and `bracket.png`.

    Returns:
        The PNG paths: the placement cards in `CARD_FORMATS` order, then the bracket.

    Raises:
        VisualError: If a card cannot be built (checked before the browser starts), or the browser fails.
    """
    pages = {
        CARD_PNG.format(format=fmt): (render_placements(outlook, info, fmt), size) for fmt, size in CARD_FORMATS.items()
    }
    pages[BRACKET_PNG] = (render_bracket(outlook, info), (BRACKET_CANVAS.width, BRACKET_CANVAS.height))
    return export_pages(pages, folder)


def _render(template: str, header: HeaderContext, context: PlacementsContext | BracketContext) -> str:
    """Render a card, its header's and its brand's values read by their own names."""
    return render_template(TEMPLATES_DIR, template, header['brand'], header, context)


def _header(info: CardInfo, outlook: BracketOutlook, size: tuple[int, int]) -> HeaderContext:
    """The values both cards show around their body."""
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


def _placement_row(
    position: int, team: str, shares: Mapping[str, float], expected: float, info: CardInfo
) -> PlacementRow:
    """A team's row: its placement strip, the most likely placement outlined."""
    likely = max(shares, key=shares.__getitem__)  # the best placement among equally likely ones
    cells = tuple(
        PlaceCell(
            label=format_share(share).removesuffix('%'),  # the legend says the values are percentages
            low=share < LOW_SHARE,
            heat=round(min(share / HEAT_FULL_SHARE, 1.0), 3),
            likely=label == likely,
        )
        for label, share in shares.items()
    )
    logo = card_logo(info.logos.teams.get(team), watermark=True)
    return PlacementRow(position, team, f'{expected:.1f}', cells, logo)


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
