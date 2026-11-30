"""Reporting module for portwright.

Provides data models and a simple append-only markdown report writer.
"""

from .models import UnconvertedPattern
from .report_writer import append_file_result

__all__ = [
    "UnconvertedPattern",
    "append_file_result",
]
