from __future__ import annotations
"""
Logger central - pakai stdlib logging, tanpa dependency eksternal.
"""
import logging
import sys
import os

def get_logger(name: str = "verifikasi_pd"):
    _logger = logging.getLogger(name)
    if _logger.handlers:
        return _logger

    log_level_str = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, log_level_str, logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter(
        fmt="[%(asctime)s] %(levelname)s | %(name)s | %(message)s",
        datefmt="%H:%M:%S"
    )
    handler.setFormatter(formatter)
    
    _logger.addHandler(handler)
    _logger.setLevel(level)
    _logger.propagate = False
    return _logger

# Ini yang di-import: from ..utils.logger import logger
logger = get_logger()