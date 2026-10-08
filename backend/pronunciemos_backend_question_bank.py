"""Compatibility entry point; never expose a separate unsecured application."""
from main import app, root

__all__ = ["app", "root"]
