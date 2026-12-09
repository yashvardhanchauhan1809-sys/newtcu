"""Locations of the files that ship inside the package."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
SAMPLE_DATA_DIR = PACKAGE_DIR / "sample_data"
