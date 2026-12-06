"""One logging setup for every command: UTC timestamp, level, logger, message to stderr.

UTC so that local runs and container runs produce comparable timestamps.
"""

import logging
import time

FORMAT = "%(asctime)sZ %(levelname)-7s %(name)s: %(message)s"


def configure_logging(level: str) -> None:
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=level, format=FORMAT, datefmt="%Y-%m-%dT%H:%M:%S", force=True)
