"""Regional pools: which RLCS region a team plays in, and whether it came through a last-chance qualifier.

Regions only meet at international events (Majors, Worlds), so a rating built on one region's results says little
about another's until they do. A match's region is read from its RLCS page (`.../2026/Europe/Open_1`); international
and non-RLCS pages have none. A player's region is that of their latest regional RLCS match, and a side's region the
one most of its players share. Last-chance qualifiers (`LCQ_PAGE_PATTERNS`) are regional events whose field leaves the
region's best teams out, so winning one says less than winning a regular Open. Everything is tracked in date order:
a side is placed with the matches before it only.
"""

# Standard library
import re
from collections import Counter
from dataclasses import dataclass, field

# Local
from .constants import LCQ_PAGE_PATTERNS, RLCS_REGIONS, RLCS_ROOT
from .models import PlayedMatch

_REGIONS = '|'.join(map(re.escape, RLCS_REGIONS))
REGION_SEGMENT = re.compile(f'/({_REGIONS})(/|$)')
LCQ_PAGE = re.compile('|'.join(LCQ_PAGE_PATTERNS))


def page_region(page: str) -> str | None:
    """Return the RLCS region a page belongs to.

    Args:
        page: A Liquipedia page holding matches.

    Returns:
        The region's page segment (`Europe`...); None for an international or a non-RLCS page.
    """
    found = REGION_SEGMENT.search(page) if page.startswith(RLCS_ROOT) else None
    return found.group(1) if found else None


def is_lcq(page: str) -> bool:
    """Return whether a page belongs to a last-chance qualifier (a regional event without the region's best teams).

    Args:
        page: A Liquipedia page holding matches.

    Returns:
        True for a regional RLCS page matching `LCQ_PAGE_PATTERNS`.
    """
    return page_region(page) is not None and LCQ_PAGE.search(page) is not None


@dataclass(frozen=True)
class SidePool:
    """Where a side stands before a match.

    Attributes:
        region: The region most of its players last played in; None when unknown or split evenly.
        from_lcq: Whether most of its players' latest regional event was a last-chance qualifier.
    """

    region: str | None
    from_lcq: bool


@dataclass
class Pools:
    """Each player's latest regional RLCS match, kept up to date one match at a time."""

    _latest: dict[str, tuple[str, bool]] = field(default_factory=dict)  # player -> (region, last-chance qualifier)

    def side(self, players: frozenset[str]) -> SidePool:
        """Return where a side stands, from its players' latest regional matches.

        Args:
            players: Player pages of its roster (empty when unknown).

        Returns:
            Its pool: a region (or the last-chance status) only when more than half its players share it.
        """
        known = [self._latest[player] for player in players if player in self._latest]
        majority = len(players) / 2
        regions = Counter(region for region, _ in known).most_common(1)
        region = regions[0][0] if regions and regions[0][1] > majority else None
        from_lcq = sum(lcq for _, lcq in known) > majority
        return SidePool(region, from_lcq)

    def record(self, match: PlayedMatch) -> None:
        """Record a played match: on a regional RLCS page, it becomes its players' latest regional match.

        Args:
            match: The match, after it was predicted.
        """
        region = page_region(match.page)
        if region is None:
            return
        lcq = is_lcq(match.page)
        for opponent in match.opponents:
            for player in opponent.players:
                self._latest[player.page] = (region, lcq)
