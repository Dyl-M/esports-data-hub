"""Freeze the forecasts of every pair of the RLCS 2027 Kick-Off's teams before it starts (Dec 9-13, 2026, London).

Run once every slot is filled on Liquipedia (the four Open winners included), the cache is refreshed
(`uv run python -m edh.predictions.run`) and the forecasts tuned (`predict --tune`), before December 9:
`uv run python -m _scripts.freeze_kickoff_2027`. Freezes each file of `FILES` not frozen yet, in
`_data/predictions/kickoff_2027/`, never overwritten; commit them so their date shows they came first:

- `frozen.json`: the first freeze (Nov 23), before the rating inflation adjustments (#75)
- `frozen_adjusted.json`: with them (region offsets, roster continuity, qualifier weight)
- `frozen_adjusted_no_opens.json`: with them, the Kick-Off Opens left out of the history (#77)
"""

# Standard library
import datetime as dt
import logging
import sys
from pathlib import Path

# Local
from edh import paths
from edh.exceptions import EsportsDataHubError
from edh.lpdb import open_client
from edh.predictions.constants import FROZEN_JSON, PREDICTIONS_FOLDER
from edh.predictions.freeze import Event, freeze

PAGE = 'Rocket_League_Championship_Series/Club_Championship/2027/Kick-Off'
FIRST_DAY = dt.date(2026, 12, 9)
FOLDER = 'kickoff_2027'
OPENS = r'^Rocket_League_Championship_Series/Club_Championship/2027/Kick-Off/'  # the regional Opens' pages
FILES = {
    FROZEN_JSON: (),
    'frozen_adjusted.json': (),
    'frozen_adjusted_no_opens.json': (OPENS,),
}  # each frozen file and the pages it leaves out of the history

logger = logging.getLogger(__name__)


def frozen_path(name: str = FROZEN_JSON) -> Path:
    """Return one of the Kick-Off's frozen files.

    Args:
        name: The file's name (one of `FILES`).

    Returns:
        `_data/predictions/kickoff_2027/<name>`.
    """
    return paths.DATA_DIR / PREDICTIONS_FOLDER / FOLDER / name


def main() -> int:
    """Freeze the Kick-Off's forecasts into each file not frozen yet, and log what was saved.

    Returns:
        The exit code: 0 on success, 1 on error.
    """
    logging.basicConfig(level=logging.INFO, format='%(levelname)s - %(message)s')
    for name in ('httpx2', 'httpcore2'):
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        with open_client() as client:
            for name, left_out in FILES.items():
                path = frozen_path(name)
                if path.exists():
                    logger.info('Already frozen: %s', path)
                    continue
                content = freeze(client, Event(PAGE, FIRST_DAY, left_out), path)
                logger.info(
                    'Froze %d teams, %d pairs (history through %s): %s',
                    len(content['teams']),
                    len(content['pairs']),
                    content['history_through'],
                    path,
                )
    except EsportsDataHubError as error:
        logger.error('%s', error)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
