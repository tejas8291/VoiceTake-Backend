"""Stable Uvicorn entry point; application wiring lives in api.application."""
from voice_take.api.application import app

__all__ = ["app"]
