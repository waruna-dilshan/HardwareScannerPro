"""Shared product identity and asset lookup."""
import os
import sys

APP_NAME = "Hardware Scanner Pro"
APP_VERSION = "2.0"
APP_TAGLINE = "Component integrity audit for laptop service"
DEVELOPER = "Lyra Intelligence"
DEVELOPER_LINE = f"Developed by {DEVELOPER}"


def resource_path(name: str) -> str | None:
    """Locate a bundled asset in development, next to the exe, or inside a PyInstaller bundle."""
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, name))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), name))
    candidates.append(os.path.join(os.getcwd(), name))
    for path in candidates:
        if os.path.exists(path):
            return path
    return None
