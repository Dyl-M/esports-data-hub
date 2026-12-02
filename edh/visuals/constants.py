"""Constants for the visuals shared by every project (cards, logos, PNG export)."""

# Local
from ..lpdb import LPDB_APP_NAME

# === Logos ===

# Logo downloads (liquipedia.net/commons): Liquipedia asks for a User-Agent naming the tool and a contact
LOGO_USER_AGENT = f'{LPDB_APP_NAME} (https://github.com/Dyl-M/esports-data-hub)'
LOGO_TIMEOUT = 20.0  # seconds per logo download
LOGOS_JSON = 'logos.json'  # logos manifest: address and file of each logo, in the logos folder
# Team logos on a card cover the same area whatever their shape; aspect ratios beyond this are clamped, so a very wide
# or very tall logo does not turn into a thin line
MAX_LOGO_ASPECT = 2.5
# Team logo watermarks are drawn in grayscale, their tones stretched from this gray (darkest drawn tone, 0-255) to
# white (lightest): a dark fill (Geekay's navy triangle) stays visible on the dark card without being bleached, and the
# logo keeps its full inner contrast
WATERMARK_FLOOR = 100
OPAQUE_ALPHA = 128  # pixels more opaque than this count as drawn when measuring a logo's tones
MEDIA_TYPE_PNG = 'image/png'
MEDIA_TYPE_SVG = 'image/svg+xml'
LOGO_MEDIA_TYPES = {
    '.png': MEDIA_TYPE_PNG,
    '.svg': MEDIA_TYPE_SVG,
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
}

# === Cards ===

# Social media formats of the cards: name -> (width, height) in pixels
CARD_FORMATS: dict[str, tuple[int, int]] = {
    'portrait': (1080, 1350),  # Instagram / LinkedIn feed
    'square': (1080, 1080),
    'landscape': (1200, 675),  # X / Bluesky timeline
}
CARD_PNG = 'card_{format}.png'  # one PNG per card format
HEAT_FULL_SHARE = 0.6  # share drawn with the full heat color in a card's strips (lower shares fade out)
LOW_SHARE = 0.05  # shares below this are written dimmed in a card's strips
MIN_SHOWN_PERCENT = 0.1  # shares between 0 and this are written `<0.1%`
MAX_SHOWN_PERCENT = 99.9  # shares between this and 100 are written `>99.9%`
DATA_CREDIT = 'Liquipedia API / LPDB v3'
GAME_NAMES = {'rocketleague': 'Rocket League'}  # Liquipedia wiki -> game name (the wiki itself otherwise)
