import json

from plainfold_calendars_mcp.server import mcp  # noqa: F401  (import check)


def payload(result):
    """The tool result as a dict (structured content, falling back to the JSON text block)."""
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)
