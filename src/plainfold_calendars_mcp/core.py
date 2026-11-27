"""Calendar logic on top of usbizdays, exchange-trading-days and fx-spot-dates. No data of its own, no network.

Calendar ids: "us-federal", "nyse", "fed" (usbizdays); an ISO 10383 MIC such as "XLON" (exchange-trading-days);
a currency code such as "EUR" (fx-spot-dates). Ids are case-insensitive.
"""
import re
from datetime import date, timedelta

import exchange_trading_days as etd
import fx_spot_dates as fx
import usbizdays as us
from usbizdays import markets as us_markets

MAX_N = 10000
FX_YEARS = (2026, 2027, 2028)
HUB = "https://plainfoldhq.github.io"
HUBS = {
    "us": HUB + "/business-days/",
    "exchange": HUB + "/stock-market-holidays/",
    "fx": HUB + "/fx-settlement-holidays/",
}
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXCHANGE_NAMES = {
    "XNYS": "New York Stock Exchange", "XLON": "London Stock Exchange", "XTSE": "Toronto Stock Exchange (TSX)",
    "XETR": "Xetra (Deutsche Boerse)", "XPAR": "Euronext Paris", "XTKS": "Tokyo Stock Exchange",
    "XHKG": "Hong Kong Exchanges (HKEX)", "XASX": "Australian Securities Exchange", "XSWX": "SIX Swiss Exchange",
}
_CURRENCY_NAMES = {
    "USD": "US dollar settlement (Federal Reserve / Fedwire)", "EUR": "Euro settlement (TARGET2)",
    "GBP": "Pound sterling settlement (England and Wales bank holidays)",
    "JPY": "Japanese yen settlement (Japan bank holidays)",
    "AUD": "Australian dollar settlement (New South Wales bank holidays)",
    "NZD": "New Zealand dollar settlement (incl. Wellington Anniversary)",
}
SPOT_NOTE = ("T+2. USD pairs: day 1 is the next business day of the non-USD currency, day 2 the next day that is "
             "a business day in both currencies. Crosses: two business days of both currencies, then forward to "
             "the first day that is also a USD business day. Some banks use other rules; confirm with your "
             "counterparty.")


class CalendarError(Exception):
    """An error whose message is safe and useful to show the model."""


def _span(years):
    ys = sorted(years)
    out, i = [], 0
    while i < len(ys):
        j = i
        while j + 1 < len(ys) and ys[j + 1] == ys[j] + 1:
            j += 1
        out.append(str(ys[i]) if i == j else f"{ys[i]}-{ys[j]}")
        i = j + 1
    return ", ".join(out)


class Cal:
    def __init__(self, id, name, kind, years, note=""):
        self.id, self.name, self.kind, self.years, self.note = id, name, kind, tuple(years), note

    def describe(self):
        return {"id": self.id, "name": self.name, "type": self.kind, "covered_years": _span(self.years),
                "years": [self.years[0], self.years[-1]] if len(self.years) > 1 else [self.years[0]],
                "note": self.note}


def _probe_currency_years(c):
    ys = []
    for y in FX_YEARS:
        try:
            fx.is_business_day(c, date(y, 1, 1))
            ys.append(y)
        except fx.NotCovered:
            pass
    return ys


def _build():
    cals = [
        Cal("us-federal", "US federal government holidays (5 U.S.C. 6103)", "us", range(1971, 2051),
            "Observed-date rule: Saturday holiday -> Friday, Sunday -> Monday."),
        Cal("nyse", "NYSE trading calendar (usbizdays rules, incl. early closes)", "us", range(2000, 2051),
            "Rule-based; includes past unscheduled closures. Compare with exchange id XNYS (2026-2028)."),
        Cal("fed", "Federal Reserve Banks holidays", "us", range(2000, 2051),
            "Saturday holidays are not moved; Sunday holidays move to Monday."),
    ]
    for mic in etd.EXCHANGES:
        cals.append(Cal(mic, _EXCHANGE_NAMES.get(mic, mic), "exchange", etd.YEARS,
                        "Trading days, holidays and early closes."))
    for c in fx.CURRENCIES:
        cals.append(Cal(c, _CURRENCY_NAMES.get(c, c), "fx", _probe_currency_years(c), "Settlement business days."))
    return {c.id: c for c in cals}


CALENDARS = _build()

_REGULAR_CLOSE = {}


def _regular_close(mic):
    """Most common close_time over the first covered year: anything else is an early close."""
    if mic not in _REGULAR_CLOSE:
        counts, d, y = {}, date(etd.YEARS[0], 1, 1), etd.YEARS[0]
        while d.year == y:
            t = etd.close_time(mic, d)
            if t:
                counts[t] = counts.get(t, 0) + 1
            d += timedelta(days=1)
        _REGULAR_CLOSE[mic] = max(counts, key=counts.get)
    return _REGULAR_CLOSE[mic]


# ---------- input handling

def get_cal(calendar):
    if not isinstance(calendar, str):
        raise CalendarError("calendar must be a string; call list_calendars for valid ids")
    key = calendar.strip()
    cal = CALENDARS.get(key.lower()) or CALENDARS.get(key.upper())
    if cal is None:
        raise CalendarError(f"unknown calendar {calendar!r}; valid ids: {', '.join(CALENDARS)}")
    return cal


def parse_date(s, name="date"):
    if not isinstance(s, str) or not _DATE_RE.match(s.strip()):
        raise CalendarError(f"{name} must be an ISO date YYYY-MM-DD, got {s!r}")
    try:
        return date.fromisoformat(s.strip())
    except ValueError:
        raise CalendarError(f"{name} {s!r} is not a real calendar date") from None


def check_n(n):
    if isinstance(n, bool) or not isinstance(n, int):
        raise CalendarError("n must be an integer")
    if abs(n) > MAX_N:
        raise CalendarError(f"n must be between -{MAX_N} and {MAX_N}")
    return n


def _out_of_coverage(cal, detail):
    return CalendarError(f"{cal.id}: {detail}. Covered years for {cal.id}: {_span(cal.years)}. "
                         f"Full 2000-2050 data: {HUBS[cal.kind]}")


def _need(cal, d, what="date"):
    if d.year not in cal.years:
        raise _out_of_coverage(cal, f"{what} {d.isoformat()} is outside coverage")


def _guard(cal, fn):
    """Run fn; turn the packages' NotCovered/KeyError/ValueError into CalendarError."""
    try:
        return fn()
    except (etd.NotCovered, fx.NotCovered) as e:
        raise _out_of_coverage(cal, str(e)) from None
    except (KeyError, ValueError) as e:
        msg = e.args[0] if isinstance(e, KeyError) and e.args else str(e)
        raise CalendarError(f"{cal.id}: {msg}") from None


# ---------- primitives per calendar kind

def _bd(cal, d):
    if cal.kind == "us":
        return us.is_business_day(d, cal.id.replace("us-", ""))
    if cal.kind == "exchange":
        return etd.is_trading_day(cal.id, d)
    return fx.is_business_day(cal.id, d)


def _us_name(cal):
    return cal.id.replace("us-", "")


def _holiday_name(cal, d):
    if cal.kind == "us":
        return us.holiday_name(d, _us_name(cal))
    return _holiday_map(cal, d.year).get(d)


def _holiday_map(cal, year):
    if cal.kind == "us":
        out, d = {}, date(year, 1, 1)
        while d.year == year:
            n = us.holiday_name(d, _us_name(cal))
            if n and d.weekday() < 5:
                out[d] = n
            d += timedelta(days=1)
        return out
    mod = etd if cal.kind == "exchange" else fx
    return dict(mod.holidays(cal.id, year))


def _early(cal, d):
    """Close time 'HH:MM' if d is an early close on this calendar, else None."""
    if cal.id == "nyse":
        return "13:00" if d in us_markets.nyse_early_closes(d.year) and us.is_business_day(d, "nyse") else None
    if cal.kind == "exchange":
        t = etd.close_time(cal.id, d)
        return t if t and t != _regular_close(cal.id) else None
    return None


def _early_list(cal, year):
    out, d = [], date(year, 1, 1)
    while d.year == year:
        if d.weekday() < 5:
            t = _early(cal, d)
            if t:
                item = {"date": d.isoformat(), "close": t}
                if cal.id == "nyse":
                    item["name"] = us_markets.nyse_early_closes(year)[d]
                out.append(item)
        d += timedelta(days=1)
    return out


# ---------- public operations (return plain dicts)

def list_calendars():
    return {"calendars": [c.describe() for c in CALENDARS.values()],
            "note": "Ids are case-insensitive. 'nyse' (rule-based, 2000-2050) and 'XNYS' (2026-2028) are two "
                    "independent NYSE calendars."}


def is_business_day(calendar, date_str):
    cal, d = get_cal(calendar), parse_date(date_str)
    _need(cal, d)

    def run():
        return _bd(cal, d)
    bd = _guard(cal, run)
    out = {"date": d.isoformat(), "calendar": cal.id, "weekday": d.strftime("%A"), "business_day": bd,
           "holiday": _guard(cal, lambda: _holiday_name(cal, d)),
           "early_close": _guard(cal, lambda: _early(cal, d)) if bd else None}
    return out


def _add(cal, d, n):
    _need(cal, d, "start date")
    if cal.kind == "us":
        r = _guard(cal, lambda: us.add_business_days(d, n, _us_name(cal)))
    elif cal.kind == "exchange":
        r = _guard(cal, lambda: etd.add_trading_days(cal.id, d, n))
    elif n >= 0:
        r = _guard(cal, lambda: fx.add_business_days([cal.id], d, n))
    else:
        def back():
            x, left = d, -n
            while left:
                x -= timedelta(days=1)
                left -= bool(fx.is_business_day(cal.id, x))
            return x
        r = _guard(cal, back)
    _need(cal, r, "result date")
    return r


def add_business_days(calendar, date_str, n):
    cal, d, n = get_cal(calendar), parse_date(date_str), check_n(n)
    r = _add(cal, d, n)
    rule = ("n business days after the start date (before it when n < 0); the start date itself is not counted. "
            "n = 0 returns the start date if it is a business day, otherwise the next business day.")
    return {"calendar": cal.id, "date": d.isoformat(), "n": n, "result": r.isoformat(), "convention": rule}


def business_days_between(calendar, start, end):
    cal, s, e = get_cal(calendar), parse_date(start, "start"), parse_date(end, "end")
    _need(cal, s, "start date")
    _need(cal, e, "end date")
    if cal.kind == "exchange":
        count = _guard(cal, lambda: etd.trading_days_between(cal.id, s, e))
        conv = "Trading days d with start <= d <= end: BOTH ends included. 0 when start is after end."
    elif cal.kind == "us":
        count = _guard(cal, lambda: us.business_days_between(s, e, _us_name(cal)))
        conv = ("Business days d with start <= d < end: start included, end excluded. When end is before start "
                "the result is minus the count for end <= d < start.")
    else:
        def loop():
            a, b, sign = (s, e, 1) if s <= e else (e, s, -1)
            n, d = 0, a
            while d < b:
                n += bool(fx.is_business_day(cal.id, d))
                d += timedelta(days=1)
            return sign * n
        count = _guard(cal, loop)
        conv = ("Business days d with start <= d < end: start included, end excluded. When end is before start "
                "the result is minus the count for end <= d < start. Counted by this server from the "
                "package's is_business_day (the package has no counting function).")
    return {"calendar": cal.id, "start": s.isoformat(), "end": e.isoformat(), "count": count, "convention": conv}


def next_business_day(calendar, date_str):
    cal, d = get_cal(calendar), parse_date(date_str)
    r = _add(cal, d, 1)
    return {"calendar": cal.id, "date": d.isoformat(), "next_business_day": r.isoformat(),
            "note": "Strictly after the given date."}


def previous_business_day(calendar, date_str):
    cal, d = get_cal(calendar), parse_date(date_str)
    r = _add(cal, d, -1)
    return {"calendar": cal.id, "date": d.isoformat(), "previous_business_day": r.isoformat(),
            "note": "Strictly before the given date."}


def holidays(calendar, year):
    cal = get_cal(calendar)
    if isinstance(year, bool) or not isinstance(year, int):
        raise CalendarError("year must be an integer such as 2026")
    if year not in cal.years:
        raise _out_of_coverage(cal, f"year {year} is outside coverage")
    hm = _guard(cal, lambda: _holiday_map(cal, year))
    out = {"calendar": cal.id, "year": year,
           "holidays": [{"date": d.isoformat(), "name": n} for d, n in sorted(hm.items())],
           "note": "Weekday closures only (weekends are always closed)."}
    if cal.id == "nyse" or cal.kind == "exchange":
        out["early_closes"] = _guard(cal, lambda: _early_list(cal, year))
    return out


def fx_spot_date(pair, trade_date):
    if not isinstance(pair, str):
        raise CalendarError("pair must be a string such as 'EURUSD'")
    p = pair.upper().replace("/", "").strip()
    d = parse_date(trade_date, "trade_date")
    if len(p) != 6 or not p.isalpha():
        raise CalendarError(f"pair must be two 3-letter currency codes such as EURUSD, got {pair!r}")
    a, b = p[:3], p[3:]
    for c in (a, b):
        if c not in fx.CURRENCIES:
            raise CalendarError(f"unsupported currency {c}; supported: {', '.join(fx.CURRENCIES)}")
    if a == b:
        raise CalendarError(f"not a currency pair: {p}")
    if d.weekday() >= 5:
        raise CalendarError(f"trade_date {d.isoformat()} is a weekend; give a weekday")
    both = sorted(set(CALENDARS[a].years) & set(CALENDARS[b].years))
    if not both:
        raise CalendarError(f"{p}: no year is covered for both currencies. Full 2000-2050 data: {HUBS['fx']}")
    pc = Cal(p, p, "fx", both)
    _need(pc, d, "trade date")
    r = _guard(pc, lambda: fx.spot_date(p, d))
    return {"pair": p, "trade_date": d.isoformat(), "spot_date": r.isoformat(), "convention": SPOT_NOTE}
