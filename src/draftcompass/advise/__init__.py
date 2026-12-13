"""Headless recommendations for a saved DraftCompass draft."""

from .board import advise
from .record import canonical_json, record_display

__all__ = ['advise', 'canonical_json', 'record_display']
