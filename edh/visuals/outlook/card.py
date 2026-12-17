"""Outlook card: one row per team with its qualification share and the share of each final rank.

The card shows the league's first qualification slot (e.g. Playoffs); the rank strip leaves a gap after the last rank of
every slot. Logos (competition, top right; teams, as watermarks behind their names) are optional: the local `logos/`
folder of the league may lack some or all of them (`EventInfo.logos`). Brand files, logos and their sizing are shared
with every card (`edh.visuals.cards`).

The template (`templates/card.html.j2`) is public, for transparency. Tests use placeholders from
`_tests/fixtures/visuals/` (brand files, and a template printing every context value).
"""

# Standard library
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import TypedDict

# Local
from ...exceptions import VisualError
from ...predictions.constants import MODEL_NAMES
from ...scenarios.constants import METHOD_EXHAUSTIVE, METHOD_MONTE_CARLO, METHOD_WINNERS_FIRST, ODDS_UNIFORM
from ...scenarios.models import EventInfo, LeagueConfig, QualificationSlot, ScenarioReport, TeamOutlook
from ..cards import BrandContext, brand_context, card_logo, format_share, render_template
from ..constants import CARD_FORMATS, DATA_CREDIT, GAME_NAMES, HEAT_FULL_SHARE, LOW_SHARE
from ..models import CardLogo, Theme

STAGE_LABEL = 'League Play'
# Method shown in the card footer: name, short description
METHOD_LABELS = {
    METHOD_EXHAUSTIVE: ('Exhaustive', 'every combination of the remaining results'),
    METHOD_WINNERS_FIRST: ('Semi-exhaustive', 'every series winner, scores only where teams tie (exact)'),
    METHOD_MONTE_CARLO: ('Monte Carlo', 'random samples of the remaining results'),
}
UNIFORM_NOTE = 'every remaining score equally likely'  # footer note of uniform odds
TEMPLATES_DIR = Path(__file__).parent / 'templates'
CARD_TEMPLATE = 'card.html.j2'
STRIP_GAP = '6px'  # width of the gap marking a slot cutoff in the rank strip


@dataclass(frozen=True)
class StripCell:
    """One rank of a team's rank strip.

    Attributes:
        label: Share of scenarios ending at this rank, as a percentage without the sign (`60.9`, `100`, `-` for 0).
        low: Whether the share is below `LOW_SHARE` (label dimmed).
        heat: Color intensity, 0 (surface color) to 1 (full heat color).
        projected: Whether this is the team's projected rank (outlined).
        gap_after: Whether a slot cutoff follows this rank.
    """

    label: str
    low: bool
    heat: float
    projected: bool
    gap_after: bool


@dataclass(frozen=True)
class CardRow:
    """One team row of the card.

    Attributes:
        position: Position in the projected standings.
        team: Team name.
        share: Qualification share text (`98.5%`), empty when a badge replaces it.
        tiebreak: Share of scenarios where a goal difference / manual tiebreak still settles the slot (`0.1%`), empty
            when none; part of it is already counted in `share`, ties being split evenly.
        badge: `in` / `out` when the outcome is certain (exact evaluation only), else empty.
        qualified_width: Qualified share as a bar width, in percent.
        undecided_width: Tiebreak share as a bar width, in percent.
        cells: Rank strip, rank 1 first.
        logo: Team logo, None when unknown.
    """

    position: int
    team: str
    share: str
    tiebreak: str
    badge: str
    qualified_width: float
    undecided_width: float
    cells: tuple[StripCell, ...]
    logo: CardLogo | None = None


class CardContext(TypedDict):
    """Values the card template displays (see `card_context`); the brand's are read by their own names."""

    brand: BrandContext
    format: str
    width: int
    height: int
    theme: Theme
    eyebrow: str
    league: str
    slot: str
    remaining: int
    scenarios: str
    scenario_unit: str
    format_rule: str
    exact: bool
    method: str
    method_note: str
    odds_note: str
    organizers: str
    event_logo: CardLogo | None
    credit: str
    ranks: int
    strip_columns: str
    rows: list[CardRow]


def odds_note(odds: str) -> str:
    """Say in the footer how the remaining scores were weighted.

    Args:
        odds: Odds label of the outlook: `uniform`, else `<model>_<identity>`.

    Returns:
        The note, e.g. `scores weighted by Elo on players`.
    """
    if odds == ODDS_UNIFORM:
        return UNIFORM_NOTE
    model, _, identity = odds.rpartition('_')
    return f'scores weighted by {MODEL_NAMES.get(model, model)} on {identity}'


def render_card(report: ScenarioReport, config: LeagueConfig, event: EventInfo, *, fmt: str, as_of: date) -> str:
    """Render the outlook card as a standalone HTML page sized to the format.

    Args:
        report: Evaluated scenarios.
        config: League format (qualification slots, series length, wiki, theme).
        event: Event details (organizers, downloaded logos).
        fmt: Card format, a key of `CARD_FORMATS`.
        as_of: Date shown on the card.

    Returns:
        The HTML page.

    Raises:
        VisualError: If the format is unknown, the league has no qualification slot, or the template or a brand
            file (kept out of git) is missing.
    """
    context = card_context(report, config, event, fmt=fmt, as_of=as_of)
    return render_template(TEMPLATES_DIR, CARD_TEMPLATE, context['brand'], context)


def card_context(
    report: ScenarioReport, config: LeagueConfig, event: EventInfo, *, fmt: str, as_of: date
) -> CardContext:
    """Build the values the card template displays.

    Args:
        report: Evaluated scenarios.
        config: League format.
        event: Event details.
        fmt: Card format, a key of `CARD_FORMATS`.
        as_of: Date shown on the card.

    Returns:
        The template context.

    Raises:
        VisualError: If the format is unknown or the league has no qualification slot.
    """
    if fmt not in CARD_FORMATS:
        raise VisualError(f'Unknown card format {fmt!r} (formats: {", ".join(CARD_FORMATS)})')
    slot = primary_slot(report, config)
    ranks = report.rank_count
    cutoffs = {item.last for item in config.qualification if item.last < ranks}
    width, height = CARD_FORMATS[fmt]
    theme = config.theme
    return {
        'format': fmt,
        'width': width,
        'height': height,
        'theme': theme,
        'brand': brand_context(theme),
        'eyebrow': f'{GAME_NAMES.get(config.wiki, config.wiki)} · {STAGE_LABEL} · {as_of.day} {as_of:%b %Y}',
        'league': report.league,
        'slot': slot.label,
        'remaining': report.remaining,
        'scenarios': f'{report.scenarios:,}',
        'scenario_unit': 'scenarios' if report.exact else 'simulations',
        'format_rule': f'Bo{config.best_of} · {_slot_range(slot)} → {slot.label}',
        'exact': report.exact,
        'method': METHOD_LABELS[report.method][0],
        'method_note': METHOD_LABELS[report.method][1],
        'odds_note': odds_note(report.odds),
        'organizers': ', '.join(event.organizers),
        'event_logo': card_logo(event.logos.event),
        'credit': DATA_CREDIT,
        'ranks': ranks,
        'strip_columns': _strip_columns(ranks, cutoffs),
        'rows': [
            replace(
                _row(position, outlook, slot, cutoffs, exact=report.exact),
                logo=card_logo(event.logos.teams.get(outlook.team), watermark=True),
            )
            for position, outlook in enumerate(report.teams, start=1)
        ],
    }


def primary_slot(report: ScenarioReport, config: LeagueConfig) -> QualificationSlot:
    """Return the qualification slot the card shows: the league's first one.

    Args:
        report: Evaluated scenarios.
        config: League format.

    Returns:
        The slot.

    Raises:
        VisualError: If the league has no slot, or the report does not cover it.
    """
    if not config.qualification:
        raise VisualError(f'{config.name} has no qualification slot to show on the card')
    slot = config.qualification[0]
    if slot.label not in report.slot_labels:
        raise VisualError(f'The outlook of {report.league} has no {slot.label!r} shares (re-evaluate the league)')
    return slot


def _row(position: int, outlook: TeamOutlook, slot: QualificationSlot, cutoffs: set[int], *, exact: bool) -> CardRow:
    """Build the card row of a team."""
    qualified, undecided = outlook.qualified[slot.label], outlook.undecided[slot.label]
    badge = ''
    if exact and qualified == 1:
        badge = 'in'
    elif exact and qualified == 0 and undecided == 0:
        badge = 'out'
    cells = tuple(
        StripCell(
            label=format_share(share).removesuffix('%'),  # the legend says the values are percentages
            low=share < LOW_SHARE,
            heat=round(min(share / HEAT_FULL_SHARE, 1.0), 3),
            projected=rank == outlook.projected_rank,
            gap_after=rank in cutoffs,
        )
        for rank, share in enumerate(outlook.rank_shares, start=1)
    )
    return CardRow(
        position=position,
        team=outlook.team,
        share='' if badge else format_share(outlook.slot_share[slot.label]),
        tiebreak=format_share(undecided) if undecided and not badge else '',
        badge=badge,
        qualified_width=round(qualified * 100, 2),
        undecided_width=round(undecided * 100, 2),
        cells=cells,
    )


def _slot_range(slot: QualificationSlot) -> str:
    """Describe the ranks of a slot: `Top 4`, or `#5-8` when it does not start at the top."""
    return f'Top {slot.last}' if slot.first == 1 else f'#{slot.first}-{slot.last}'


def _strip_columns(ranks: int, cutoffs: set[int]) -> str:
    """CSS grid columns of the rank strip: one track per rank, a narrow gap track after each cutoff."""
    tracks: list[str] = []
    for rank in range(1, ranks + 1):
        tracks.append('1fr')
        if rank in cutoffs:
            tracks.append(STRIP_GAP)
    return ' '.join(tracks)
