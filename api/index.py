"""Vercel entry point: serves the page from app.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import Handler as handler  # noqa: E402,F401
