"""Plainfold calendars MCP server: business days, market holidays and FX spot dates for AI assistants."""
__version__ = "0.1.0"
__all__ = ["__version__", "main", "mcp"]


def __getattr__(name):
    if name in ("main", "mcp"):
        from . import server
        return getattr(server, name)
    raise AttributeError(name)
