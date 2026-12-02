# Visuals (`edh.visuals`)

Every card of the project, one subpackage per card family, on shared tools: the projects keep the engineering, the
visuals live here. `outlook/` holds the [outlook card](/edh/scenarios/README.md) of the league play scenarios,
`brackets/` the [placement card and predicted bracket](/edh/brackets/README.md); how to produce each card is in its
project's README. Nothing here runs on its own.

- **Brand files** (avatar, JetBrains Mono, social icons) live in `edh/assets/`, **kept out of git**: rendering a card
  without them raises `VisualError`. Tests use placeholders from `_tests/fixtures/visuals/assets/`
- **Logos** are downloaded from Liquipedia into an event's `logos/` folder (gitignored), with a manifest
  (`logos.json`) so an unchanged address is not downloaded again; a failed download is logged and the card is drawn
  without it. On a card, logos are cropped to their drawn content and sized to cover the same area; team watermarks
  are grayscale
- **PNG export** needs Playwright's Chromium (`uv run playwright install --only-shell chromium`)

## Module map

| Module         | Role                                                                                                   |
|----------------|--------------------------------------------------------------------------------------------------------|
| `constants.py` | Logo downloads and tones, card formats (`CARD_FORMATS`), strip shades, share labels, data credit       |
| `models.py`    | `Theme` (validated colors), `Logos` (files), `CardLogo` (embedded, sized)                              |
| `logos.py`     | `download_logos`, `read_logos`, `trimmed_logo` (cropped, watermark tones)                              |
| `cards.py`     | `render_template` (Jinja2), `brand_context`, `card_logo`, `data_uri`, `format_share`                   |
| `export.py`    | `export_pages`: HTML pages to PNG files, each at its size, in one headless Chromium session            |
| `outlook/`     | Outlook card: context and HTML (`card.py`, `templates/card.html.j2`), PNGs (`export.py`)               |
| `brackets/`    | Placement card and predicted bracket (`cards.py`, `templates/`), Liquipedia's layout (`layout.py`)     |

The templates are public, so anyone can check how a card displays the results.
