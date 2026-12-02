"""Data models shared by the visuals: theme colors, logo files, embedded logos."""

# Standard library
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

HEX_COLOR = re.compile(r'#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})')


@dataclass(frozen=True)
class Theme:
    """Colors of a card, tuned per competition (e.g. league.json `theme`); the neutral palette by default.

    Qualified / eliminated / tiebreak colors are fixed across themes. Every color is `#rrggbb`, or `#rrggbbaa` for
    a translucent one.

    Attributes:
        background: Card background.
        surface: Empty cells and bar tracks.
        line: Row separators.
        text: Main text.
        muted: Labels and secondary text.
        heat: Strip color (probability of a rank or place).
        accent: Title highlight.
        glow: Radial glow in the top right corner (usually translucent).
    """

    background: str = '#11141b'
    surface: str = '#1a1e28'
    line: str = '#2a3040'
    text: str = '#eceff5'
    muted: str = '#8a93a6'
    heat: str = '#6f8cff'
    accent: str = '#6f8cff'
    glow: str = '#6f8cff1a'

    def __post_init__(self) -> None:
        """Validate the colors."""
        for name, value in asdict(self).items():
            if not HEX_COLOR.fullmatch(value):
                raise ValueError(f'theme color {name} must be #rrggbb or #rrggbbaa, got {value!r}')


@dataclass(frozen=True)
class Logos:
    """Logo files downloaded for an event (kept local, out of git).

    Attributes:
        event: The competition logo, None when unknown.
        teams: Team name -> its logo file.
    """

    event: Path | None = None
    teams: dict[str, Path] = field(default_factory=dict)


@dataclass(frozen=True)
class CardLogo:
    """A logo embedded in a card, sized to cover the same area as every other logo.

    Attributes:
        uri: The logo, cropped to its drawn content, as a data URI.
        width: Width as a multiple of the side of the square of the same area (the template sets that side).
        height: Height, same unit; `width * height` is 1 for every logo.
    """

    uri: str
    width: float
    height: float
