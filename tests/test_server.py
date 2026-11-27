"""Drive the real server through the MCP SDK client (in-memory and over stdio)."""
import asyncio
import sys

import pytest
from mcp import Client, StdioServerParameters

from plainfold_calendars_mcp.server import mcp

from conftest import payload

TOOLS = {"list_calendars", "is_business_day", "add_business_days", "business_days_between", "next_business_day",
         "previous_business_day", "holidays", "fx_spot_date"}
URL = {"us": "https://plainfoldhq.github.io/business-days/", "ex": "https://plainfoldhq.github.io/stock-market-holidays/",
       "fx": "https://plainfoldhq.github.io/fx-settlement-holidays/"}


def call(name, args=None):
    async def go():
        async with Client(mcp) as c:
            return await c.call_tool(name, args or {})
    return asyncio.run(go())


def ok(name, args=None):
    r = call(name, args)
    assert not r.is_error, r.content[0].text
    return payload(r)


def err(name, args):
    r = call(name, args)
    assert r.is_error, payload(r)
    return r.content[0].text


def test_lists_tools_with_schemas():
    async def go():
        async with Client(mcp) as c:
            return (await c.list_tools()).tools
    tools = asyncio.run(go())
    assert {t.name for t in tools} == TOOLS
    for t in tools:
        assert t.description and len(t.description) > 20
        assert t.input_schema["type"] == "object"
    n = next(t for t in tools if t.name == "add_business_days")
    assert n.input_schema["properties"]["n"]["type"] == "integer"
    assert set(n.input_schema["required"]) == {"calendar", "date", "n"}


def test_list_calendars():
    cals = ok("list_calendars")["calendars"]
    ids = [c["id"] for c in cals]
    assert ids == ["us-federal", "nyse", "fed", "XNYS", "XLON", "XTSE", "XETR", "XPAR", "XTKS", "XHKG", "XASX",
                   "XSWX", "USD", "EUR", "GBP", "JPY", "AUD", "NZD"]
    by = {c["id"]: c for c in cals}
    assert by["nyse"]["covered_years"] == "2000-2050"
    assert by["XLON"]["covered_years"] == "2026-2028"
    assert by["AUD"]["covered_years"] == "2028"
    assert by["EUR"]["covered_years"] == "2026-2028"


def test_is_business_day():
    r = ok("is_business_day", {"calendar": "nyse", "date": "2026-11-26"})
    assert r["business_day"] is False and r["holiday"] == "Thanksgiving Day" and r["early_close"] is None
    r = ok("is_business_day", {"calendar": "NYSE", "date": "2026-11-27"})  # case-insensitive
    assert r["business_day"] is True and r["early_close"] == "13:00" and r["calendar"] == "nyse"
    r = ok("is_business_day", {"calendar": "xlon", "date": "2026-12-25"})
    assert r["business_day"] is False and r["holiday"] and r["calendar"] == "XLON"
    r = ok("is_business_day", {"calendar": "XLON", "date": "2026-12-24"})
    assert r["early_close"] == "12:30"
    r = ok("is_business_day", {"calendar": "us-federal", "date": "2026-07-03"})
    assert r["business_day"] is False and r["holiday"] == "Independence Day (observed)"
    r = ok("is_business_day", {"calendar": "fed", "date": "2026-07-04"})
    assert r["business_day"] is False and r["weekday"] == "Saturday"
    r = ok("is_business_day", {"calendar": "JPY", "date": "2026-01-01"})
    assert r["business_day"] is False and r["holiday"]


def test_add_between_next_previous():
    assert ok("add_business_days", {"calendar": "nyse", "date": "2026-11-25", "n": 1})["result"] == "2026-11-27"
    assert ok("add_business_days", {"calendar": "us-federal", "date": "2026-11-25", "n": 3})["result"] == "2026-12-01"
    assert ok("add_business_days", {"calendar": "us-federal", "date": "2026-11-28", "n": 0})["result"] == "2026-11-30"
    assert ok("add_business_days", {"calendar": "XTKS", "date": "2026-12-30", "n": 1})["result"] == "2027-01-04"
    assert ok("add_business_days", {"calendar": "EUR", "date": "2026-12-24", "n": -3})["result"] == "2026-12-21"
    r = ok("business_days_between", {"calendar": "us-federal", "start": "2026-11-01", "end": "2026-12-01"})
    assert r["count"] == 19 and "excluded" in r["convention"]
    r = ok("business_days_between", {"calendar": "us-federal", "start": "2026-12-01", "end": "2026-11-01"})
    assert r["count"] == -19
    r = ok("business_days_between", {"calendar": "XNYS", "start": "2026-11-27", "end": "2026-11-27"})
    assert r["count"] == 1 and "BOTH" in r["convention"]
    r = ok("business_days_between", {"calendar": "USD", "start": "2026-11-27", "end": "2026-11-27"})
    assert r["count"] == 0 and "excluded" in r["convention"]
    assert ok("next_business_day", {"calendar": "nyse", "date": "2026-11-25"})["next_business_day"] == "2026-11-27"
    assert ok("next_business_day", {"calendar": "nyse", "date": "2026-11-27"})["next_business_day"] == "2026-11-30"
    assert ok("previous_business_day", {"calendar": "nyse", "date": "2026-11-27"})["previous_business_day"] == "2026-11-25"
    assert ok("previous_business_day", {"calendar": "GBP", "date": "2026-12-29"})["previous_business_day"] == "2026-12-24"
    assert ok("next_business_day", {"calendar": "XLON", "date": "2026-12-24"})["next_business_day"] == "2026-12-29"


def test_holidays():
    r = ok("holidays", {"calendar": "nyse", "year": 2026})
    assert len(r["holidays"]) == 10 and r["holidays"][0] == {"date": "2026-01-01", "name": "New Year's Day"}
    assert {e["date"] for e in r["early_closes"]} == {"2026-11-27", "2026-12-24"}
    r = ok("holidays", {"calendar": "XLON", "year": 2026})
    assert "2026-12-28" in {h["date"] for h in r["holidays"]} and "early_closes" in r
    r = ok("holidays", {"calendar": "us-federal", "year": 2026})
    assert len(r["holidays"]) == 11 and "early_closes" not in r
    r = ok("holidays", {"calendar": "EUR", "year": 2027})
    assert r["holidays"] and "early_closes" not in r
    assert ok("holidays", {"calendar": "AUD", "year": 2028})["holidays"]


def test_fx_spot_date():
    r = ok("fx_spot_date", {"pair": "USDJPY", "trade_date": "2026-12-29"})
    assert r["spot_date"] == "2027-01-04" and r["pair"] == "USDJPY" and "T+2" in r["convention"]
    assert ok("fx_spot_date", {"pair": "eur/usd", "trade_date": "2026-12-24"})["pair"] == "EURUSD"
    assert ok("fx_spot_date", {"pair": "EURGBP", "trade_date": "2026-12-23"})["spot_date"]


@pytest.mark.parametrize("name,args,needle", [
    ("is_business_day", {"calendar": "XLON", "date": "2030-01-01"}, ["2026-2028", URL["ex"]]),
    ("is_business_day", {"calendar": "XNYS", "date": "2025-12-31"}, ["2026-2028", URL["ex"]]),
    ("is_business_day", {"calendar": "nyse", "date": "1999-12-31"}, ["2000-2050", URL["us"]]),
    ("is_business_day", {"calendar": "us-federal", "date": "1970-12-31"}, ["1971-2050", URL["us"]]),
    ("is_business_day", {"calendar": "fed", "date": "2051-01-03"}, ["2000-2050", URL["us"]]),
    ("is_business_day", {"calendar": "EUR", "date": "2029-01-02"}, ["2026-2028", URL["fx"]]),
    ("is_business_day", {"calendar": "AUD", "date": "2026-06-01"}, ["2028", URL["fx"]]),
    ("holidays", {"calendar": "XTKS", "year": 2025}, ["2026-2028", URL["ex"]]),
    ("holidays", {"calendar": "nyse", "year": 1999}, [URL["us"]]),
    ("add_business_days", {"calendar": "nyse", "date": "2050-12-29", "n": 5}, ["result date", URL["us"]]),
    ("add_business_days", {"calendar": "XLON", "date": "2028-12-28", "n": 5}, ["Full 2000-2050 data", URL["ex"]]),
    ("add_business_days", {"calendar": "GBP", "date": "2026-01-05", "n": -5}, ["2026-2028", URL["fx"]]),
    ("business_days_between", {"calendar": "XNYS", "start": "2026-12-01", "end": "2029-01-02"}, [URL["ex"]]),
    ("next_business_day", {"calendar": "JPY", "date": "2028-12-31"}, [URL["fx"]]),
    ("fx_spot_date", {"pair": "EURUSD", "trade_date": "2028-12-28"}, ["Full 2000-2050 data", URL["fx"]]),
    ("fx_spot_date", {"pair": "AUDUSD", "trade_date": "2026-06-01"}, [URL["fx"]]),
    ("fx_spot_date", {"pair": "EURUSD", "trade_date": "2030-06-03"}, [URL["fx"]]),
])
def test_out_of_coverage_errors(name, args, needle):
    msg = err(name, args)
    for n in needle:
        assert n in msg, msg
    assert "Full 2000-2050 data: https://plainfoldhq.github.io/" in msg
    assert "polar" not in msg.lower() and "buy" not in msg.lower() and "checkout" not in msg.lower()


@pytest.mark.parametrize("name,args,needle", [
    ("is_business_day", {"calendar": "nope", "date": "2026-01-02"}, "unknown calendar"),
    ("is_business_day", {"calendar": "nyse", "date": "2026-02-30"}, "not a real calendar date"),
    ("is_business_day", {"calendar": "nyse", "date": "20260102"}, "YYYY-MM-DD"),
    ("is_business_day", {"calendar": "nyse", "date": "2026-1-2"}, "YYYY-MM-DD"),
    ("is_business_day", {"calendar": "nyse", "date": "tomorrow"}, "YYYY-MM-DD"),
    ("add_business_days", {"calendar": "nyse", "date": "2026-01-02", "n": 10001}, "10000"),
    ("add_business_days", {"calendar": "nyse", "date": "2026-01-02", "n": -10001}, "10000"),
    ("business_days_between", {"calendar": "nyse", "start": "x", "end": "2026-01-02"}, "start"),
    ("business_days_between", {"calendar": "nyse", "start": "2026-01-02", "end": "2026-13-01"}, "end"),
    ("holidays", {"calendar": "nyse", "year": 99999}, "outside coverage"),
    ("fx_spot_date", {"pair": "EURXYZ", "trade_date": "2026-12-24"}, "unsupported currency"),
    ("fx_spot_date", {"pair": "EUR", "trade_date": "2026-12-24"}, "pair"),
    ("fx_spot_date", {"pair": "EUREUR", "trade_date": "2026-12-24"}, "not a currency pair"),
    ("fx_spot_date", {"pair": "EURUSD", "trade_date": "2026-12-26"}, "weekend"),
    ("fx_spot_date", {"pair": "EURUSD", "trade_date": "nope"}, "trade_date"),
])
def test_input_validation_errors(name, args, needle):
    assert needle in err(name, args)


def test_wrong_types_rejected_by_schema():
    assert call("add_business_days", {"calendar": "nyse", "date": "2026-01-02", "n": "three"}).is_error
    assert call("add_business_days", {"calendar": "nyse", "date": "2026-01-02", "n": 1.5}).is_error
    assert call("holidays", {"calendar": "nyse"}).is_error
    assert call("no_such_tool", {}).is_error


def test_n_boundary_allowed():
    r = ok("add_business_days", {"calendar": "nyse", "date": "2026-01-02", "n": 5000})
    assert r["result"] > "2040"
    # 10000 business days from 2026 runs past 2050 -> coverage error, not a guess
    assert "2000-2050" in err("add_business_days", {"calendar": "nyse", "date": "2026-01-02", "n": 10000})


def test_results_are_json_plain():
    import json
    for name, args in [("list_calendars", {}), ("holidays", {"calendar": "XNYS", "year": 2027}),
                       ("is_business_day", {"calendar": "XNYS", "date": "2027-01-04"})]:
        json.dumps(ok(name, args))


def test_stdio_subprocess():
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "plainfold_calendars_mcp"])
        async with Client(params) as c:
            tools = {t.name for t in (await c.list_tools()).tools}
            r = await c.call_tool("fx_spot_date", {"pair": "GBPUSD", "trade_date": "2026-11-27"})
            return tools, r
    tools, r = asyncio.run(go())
    assert tools == TOOLS and not r.is_error
    assert payload(r)["spot_date"] == "2026-12-01"


def test_no_network_imports():
    import plainfold_calendars_mcp.core as core
    src = open(core.__file__, encoding="utf-8").read()
    for bad in ("urllib", "requests", "socket", "http.client", "httpx"):
        assert bad not in src
