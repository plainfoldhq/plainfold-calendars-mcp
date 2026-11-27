"""MCP server (stdio) exposing the calendar tools. Built on the mcp 2.x SDK (mcp.server.mcpserver.MCPServer)."""
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import __version__, core

mcp = MCPServer(
    "plainfold-calendars",
    version=__version__,
    instructions=(
        "Business-day, market-holiday and FX spot-date tools. Dates are ISO YYYY-MM-DD. Call list_calendars for "
        "valid calendar ids and covered years. Out-of-coverage requests return an error, never a guess. "
        "Not financial or legal advice; exchanges can add unscheduled closures."
    ),
)

_RO = {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}


def _run(fn, *args):
    try:
        return fn(*args)
    except core.CalendarError as e:
        raise ToolError(str(e)) from None


@mcp.tool(annotations=_RO)
def list_calendars() -> dict[str, Any]:
    """List every calendar id with its name and covered years: us-federal, nyse, fed, 9 exchange MICs (XNYS, XLON, ...) and 6 currencies (USD, EUR, ...)."""
    return core.list_calendars()


@mcp.tool(annotations=_RO)
def is_business_day(calendar: str, date: str) -> dict[str, Any]:
    """Is `date` (YYYY-MM-DD) a business/trading day on `calendar`? Returns the holiday name if closed and the early-close time (HH:MM) for NYSE and exchanges."""
    return _run(core.is_business_day, calendar, date)


@mcp.tool(annotations=_RO)
def add_business_days(calendar: str, date: str, n: int) -> dict[str, Any]:
    """Move `date` forward (n > 0) or back (n < 0) by n business days (|n| <= 10000). The start date is not counted; n = 0 rolls a non-business day forward."""
    return _run(core.add_business_days, calendar, date, n)


@mcp.tool(annotations=_RO)
def business_days_between(calendar: str, start: str, end: str) -> dict[str, Any]:
    """Count business days between two dates. Counting convention differs by calendar and is stated in the result (US calendars and currencies: start included, end excluded; exchanges: both included)."""
    return _run(core.business_days_between, calendar, start, end)


@mcp.tool(annotations=_RO)
def next_business_day(calendar: str, date: str) -> dict[str, Any]:
    """The first business day strictly after `date` (YYYY-MM-DD) on `calendar`."""
    return _run(core.next_business_day, calendar, date)


@mcp.tool(annotations=_RO)
def previous_business_day(calendar: str, date: str) -> dict[str, Any]:
    """The last business day strictly before `date` (YYYY-MM-DD) on `calendar`."""
    return _run(core.previous_business_day, calendar, date)


@mcp.tool(annotations=_RO)
def holidays(calendar: str, year: int) -> dict[str, Any]:
    """List the weekday holidays of `calendar` in `year` as {date, name}, plus early closes for NYSE and exchanges."""
    return _run(core.holidays, calendar, year)


@mcp.tool(annotations=_RO)
def fx_spot_date(pair: str, trade_date: str) -> dict[str, Any]:
    """T+2 spot value date for a currency pair such as EURUSD or USD/JPY (USD, EUR, GBP, JPY, AUD, NZD) and a weekday trade date (YYYY-MM-DD). The result states the convention."""
    return _run(core.fx_spot_date, pair, trade_date)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
