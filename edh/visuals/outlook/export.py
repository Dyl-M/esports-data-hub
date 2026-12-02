"""PNG export of the outlook card, one file per social format (`edh.visuals.export`)."""

# Standard library
from datetime import date
from pathlib import Path

# Local
from ...scenarios.models import EventInfo, LeagueConfig, ScenarioReport
from ..constants import CARD_FORMATS, CARD_PNG
from ..export import export_pages
from .card import render_card


def export_cards(
    report: ScenarioReport, config: LeagueConfig, event: EventInfo, folder: Path, *, as_of: date
) -> list[Path]:
    """Render the outlook card to one PNG per format of `CARD_FORMATS`.

    Args:
        report: Evaluated scenarios.
        config: League format.
        event: Event details.
        folder: Target folder (created if needed); files are named `card_<format>.png`.
        as_of: Date shown on the card.

    Returns:
        The PNG paths, in `CARD_FORMATS` order.

    Raises:
        VisualError: If the card cannot be built (checked before the browser starts), or the browser is missing or
            fails.
    """
    pages = {
        CARD_PNG.format(format=fmt): (render_card(report, config, event, fmt=fmt, as_of=as_of), size)
        for fmt, size in CARD_FORMATS.items()
    }
    return export_pages(pages, folder)
