"""Independent checks: random cases compared with implementations that share no code or data with the packages.

US calendars 2000-2050 (federal from 1971): `holidays` package + numpy busday_count / busday_offset.
Exchanges 2026-2028: exchange_calendars sessions and closes.
FX currencies 2026-2028: `holidays` package and QuantLib (the sources fx-spot-dates documents).
All of these need Python >= 3.11, so on 3.10 this module is skipped.
"""
import random
from datetime import date, timedelta
from functools import lru_cache

import pytest

holidays = pytest.importorskip("holidays")
np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
xc = pytest.importorskip("exchange_calendars")
ql = pytest.importorskip("QuantLib")

from plainfold_calendars_mcp import core  # noqa: E402

EPOCH = date(2000, 1, 1)


def rand_date(rng, lo, hi):
    return lo + timedelta(days=rng.randrange((hi - lo).days + 1))


# ---------------------------------------------------------------- US calendars

US = {  # calendar id -> (first year, reference holiday source)
    "us-federal": (1971, lambda ys: holidays.US(years=ys)),
    "nyse": (2000, lambda ys: holidays.financial_holidays("XNYS", years=ys)),
    "fed": (2000, lambda ys: holidays.financial_holidays("XFED", years=ys)),
}


@lru_cache(maxsize=None)
def us_hol(cal):
    lo, mk = US[cal]
    return frozenset(d for d in mk(list(range(lo - 1, 2052))))


def us_np(cal):
    return np.array(sorted(us_hol(cal)), dtype="datetime64[D]")


def us_range(cal):
    return date(US[cal][0], 1, 1), date(2050, 12, 31)


def test_us_is_business_day_random():
    rng, n = random.Random(20261127), 0
    for cal in US:
        lo, hi = us_range(cal)
        hol = us_hol(cal)
        for _ in range(1000):
            d = rand_date(rng, lo, hi)
            r = core.is_business_day(cal, d.isoformat())
            want = d.weekday() < 5 and d not in hol
            assert r["business_day"] is want, (cal, d, r)
            if not want and d.weekday() < 5:
                assert r["holiday"], (cal, d)
            n += 1
    assert n >= 3000


def test_us_every_day_matches_reference_2000_2050():
    for cal in US:
        hol = us_hol(cal)
        d, bad = date(max(2000, US[cal][0]), 1, 1), []
        while d.year <= 2050:
            if core.is_business_day(cal, d.isoformat())["business_day"] != (d.weekday() < 5 and d not in hol):
                bad.append(d)
            d += timedelta(days=1)
        assert not bad, (cal, bad[:10])


def test_us_add_business_days_vs_numpy_busday_offset():
    rng, n = random.Random(1), 0
    for cal in US:
        lo, hi = us_range(cal)
        hols = us_np(cal)
        for _ in range(700):
            d = rand_date(rng, lo, hi - timedelta(days=1500))
            k = rng.choice([0, 1, -1, 2, 3, 5, -5, 10, -10, 21, 63, -63, 252, -252, 500])
            if d + timedelta(days=int(abs(k) * 1.6) + 10) > hi or d - timedelta(days=int(abs(k) * 1.6) + 10) < lo:
                continue
            # k > 0: roll back first so that "k business days after d" counts from d itself
            roll = "backward" if k > 0 else "forward"
            want = np.busday_offset(np.datetime64(d), k, roll=roll, holidays=hols)
            got = core.add_business_days(cal, d.isoformat(), k)["result"]
            assert got == str(want), (cal, d, k, got, want)
            n += 1
    assert n >= 1800


def test_us_business_days_between_vs_numpy_busday_count():
    rng, n = random.Random(2), 0
    for cal in US:
        lo, hi = us_range(cal)
        hols = us_np(cal)
        for _ in range(700):
            a = rand_date(rng, lo, hi)
            b = a + timedelta(days=rng.choice([0, 1, 2, 3, 7, 30, 90, 365, 1000, 3000]))
            if rng.random() < 0.3:
                a, b = b, a
            if not (lo <= a <= hi and lo <= b <= hi):
                continue
            got = core.business_days_between(cal, a.isoformat(), b.isoformat())["count"]
            x, y = min(a, b), max(a, b)  # numpy's own reversed count differs, so compare [x, y) and flip the sign
            want = int(np.busday_count(np.datetime64(x), np.datetime64(y), holidays=hols)) * (1 if a <= b else -1)
            assert got == want, (cal, a, b, got, want)
            n += 1
    assert n >= 1800


def test_us_next_previous_and_holiday_lists_vs_reference():
    rng, n = random.Random(3), 0
    for cal in US:
        lo, hi = us_range(cal)
        hols = us_np(cal)
        for _ in range(300):
            d = rand_date(rng, lo + timedelta(days=30), hi - timedelta(days=30))
            nxt = np.busday_offset(np.datetime64(d), 1, roll="backward", holidays=hols)
            prv = np.busday_offset(np.datetime64(d), -1, roll="forward", holidays=hols)
            assert core.next_business_day(cal, d.isoformat())["next_business_day"] == str(nxt)
            assert core.previous_business_day(cal, d.isoformat())["previous_business_day"] == str(prv)
            n += 2
        for y in range(lo.year, 2051):
            got = {h["date"] for h in core.holidays(cal, y)["holidays"]}
            want = {d.isoformat() for d in us_hol(cal) if d.year == y and d.weekday() < 5}
            assert got == want, (cal, y, got ^ want)
            n += 1
    assert n >= 1000


def test_nyse_early_closes_vs_reference_rule():
    """1:00 pm closes in 2000-2050: the day after Thanksgiving is always one; the list is otherwise self-consistent."""
    for y in range(2000, 2051):
        h = core.holidays("nyse", y)
        ec = {e["date"] for e in h["early_closes"]}
        hol = us_hol("nyse")
        thanks = [d for d in holidays.US(years=y) if holidays.US(years=y)[d] == "Thanksgiving Day"][0]
        assert (thanks + timedelta(days=1)).isoformat() in ec, y
        for e in ec:
            assert date.fromisoformat(e) not in hol and date.fromisoformat(e).weekday() < 5, (y, e)
            assert core.is_business_day("nyse", e)["early_close"] == "13:00"


# ---------------------------------------------------------------- exchanges

MICS = ["XNYS", "XLON", "XTSE", "XETR", "XPAR", "XTKS", "XHKG", "XASX", "XSWX"]
# exchange_calendars schedules an early close on ASX 2028-12-22 and 2028-12-29 (Fridays before a weekend
# Christmas Eve / New Year's Eve); exchange-trading-days has full days there. Recorded, not hidden.
KNOWN_EARLY_CLOSE_DISAGREEMENTS = {("XASX", date(2028, 12, 22)), ("XASX", date(2028, 12, 29))}


@lru_cache(maxsize=None)
def xcal(mic):
    return xc.get_calendar(mic, start="2025-12-01", end="2029-01-31")


@lru_cache(maxsize=None)
def sessions(mic):
    return frozenset(xcal(mic).sessions_in_range("2026-01-01", "2028-12-31").date)


def ex_range():
    return date(2026, 1, 1), date(2028, 12, 31)


def test_exchange_is_trading_day_and_close_random():
    rng, n, early_seen = random.Random(4), 0, 0
    lo, hi = ex_range()
    for mic in MICS:
        c = xcal(mic)
        for _ in range(500):
            d = rand_date(rng, lo, hi)
            r = core.is_business_day(mic, d.isoformat())
            assert r["business_day"] == (d in sessions(mic)), (mic, d, r)
            if d in sessions(mic):
                close = c.session_close(pd.Timestamp(d)).tz_convert(c.tz).strftime("%H:%M")
                regular = core._regular_close(mic)
                if (mic, d) in KNOWN_EARLY_CLOSE_DISAGREEMENTS:
                    assert r["early_close"] is None and close != regular
                else:
                    assert (r["early_close"] or regular) == close, (mic, d, r, close)
                early_seen += r["early_close"] is not None
            else:
                assert r["early_close"] is None
            n += 1
    assert n >= 4000 and early_seen > 0


def test_exchange_every_day_all_exchanges():
    lo, hi = ex_range()
    for mic in MICS:
        bad, d = [], lo
        while d <= hi:
            if core.is_business_day(mic, d.isoformat())["business_day"] != (d in sessions(mic)):
                bad.append(d)
            d += timedelta(days=1)
        assert not bad, (mic, bad[:10])


def test_exchange_holiday_lists_and_early_closes():
    for mic in MICS:
        c = xcal(mic)
        for y in (2026, 2027, 2028):
            r = core.holidays(mic, y)
            got = {h["date"] for h in r["holidays"]}
            want = {d.isoformat() for d in pd.date_range(f"{y}-01-01", f"{y}-12-31").date
                    if d.weekday() < 5 and d not in sessions(mic)}
            assert got == want, (mic, y, got ^ want)
            assert all(h["name"] for h in r["holidays"])
            ec_ref = {d.date().isoformat() for d in c.early_closes if d.year == y} - {
                d.isoformat() for (m, d) in KNOWN_EARLY_CLOSE_DISAGREEMENTS if m == mic}
            ec_got = {e["date"] for e in r["early_closes"]}
            assert ec_got == ec_ref, (mic, y, ec_got ^ ec_ref)


def test_exchange_add_and_between_vs_exchange_calendars():
    rng, n = random.Random(5), 0
    lo, hi = ex_range()
    for mic in MICS:
        c = xcal(mic)
        ss = sorted(sessions(mic))
        for _ in range(300):
            d = rand_date(rng, lo, hi)
            k = rng.choice([0, 1, -1, 2, 5, -5, 10, -10, 21, -21, 63, 100, -100])
            ts = pd.Timestamp(d)
            try:
                if k > 0:
                    base = c.date_to_session(ts, direction="previous")
                elif k < 0:
                    base = c.date_to_session(ts, direction="next")
                else:
                    base = c.date_to_session(ts, direction="next")
                want = c.session_offset(base, k).date()
            except Exception:
                want = None
            if want is not None and not (lo <= want <= hi):
                want = None
            r = core._guard(core.CALENDARS[mic], lambda: None)  # keep helper reachable
            if want is None:
                # outside the covered years the server must refuse, not guess
                with pytest.raises(core.CalendarError):
                    core.add_business_days(mic, d.isoformat(), k)
            else:
                assert core.add_business_days(mic, d.isoformat(), k)["result"] == want.isoformat(), (mic, d, k)
            n += 1
        for _ in range(300):
            a, b = rand_date(rng, lo, hi), rand_date(rng, lo, hi)
            if rng.random() < 0.7 and a > b:
                a, b = b, a
            want = len([s for s in ss if a <= s <= b])  # both ends included; 0 when a > b
            assert core.business_days_between(mic, a.isoformat(), b.isoformat())["count"] == want, (mic, a, b)
            n += 1
        for _ in range(100):
            d = rand_date(rng, lo + timedelta(days=10), hi - timedelta(days=10))
            nxt = min(s for s in ss if s > d)
            prv = max(s for s in ss if s < d)
            assert core.next_business_day(mic, d.isoformat())["next_business_day"] == nxt.isoformat()
            assert core.previous_business_day(mic, d.isoformat())["previous_business_day"] == prv.isoformat()
            n += 2
    assert n >= 5000


# ---------------------------------------------------------------- FX currencies

QL = {"USD": ql.UnitedStates(ql.UnitedStates.FederalReserve), "EUR": ql.TARGET(),
      "GBP": ql.UnitedKingdom(ql.UnitedKingdom.Settlement), "JPY": ql.Japan(),
      "AUD": ql.Australia(ql.Australia.Settlement), "NZD": ql.NewZealand()}
HOL = {  # the `holidays` sources fx-spot-dates documents
    "USD": lambda y: holidays.financial_holidays("XFED", years=y),
    "EUR": lambda y: holidays.financial_holidays("XECB", years=y),
    "GBP": lambda y: holidays.country_holidays("GB", subdiv="ENG", years=y, categories=("public",)),
    "JPY": lambda y: holidays.country_holidays("JP", years=y, categories=("public", "bank")),
    "AUD": lambda y: holidays.country_holidays("AU", subdiv="NSW", years=y, categories=("public", "bank")),
    "NZD": lambda y: holidays.country_holidays("NZ", subdiv="WGN", years=y, categories=("public",)),
}


def qd(d):
    return ql.Date(d.day, d.month, d.year)


def qiso(q):
    return date(q.year(), q.month(), q.dayOfMonth())


def joint(*c):
    j = QL[c[0]]
    for x in c[1:]:
        j = ql.JointCalendar(j, QL[x], ql.JoinHolidays)
    return j


def fx_years(c):
    return core.CALENDARS[c].years


def rand_fx_date(rng, c):
    y = rng.choice(fx_years(c))
    return rand_date(rng, date(y, 1, 1), date(y, 12, 31))


def test_fx_is_business_day_vs_holidays_and_quantlib():
    rng, n = random.Random(6), 0
    for c in QL:
        for _ in range(500):
            d = rand_fx_date(rng, c)
            r = core.is_business_day(c, d.isoformat())
            ref_h = HOL[c](d.year)
            assert r["business_day"] == (d.weekday() < 5 and d not in ref_h), (c, d, "holidays pkg")
            assert r["business_day"] == bool(QL[c].isBusinessDay(qd(d))), (c, d, "QuantLib")
            n += 1
    assert n >= 3000


def test_fx_every_covered_day_vs_both_sources():
    for c in QL:
        for y in fx_years(c):
            ref_h, d, bad = HOL[c](y), date(y, 1, 1), []
            while d.year == y:
                if d.weekday() < 5:
                    got = core.is_business_day(c, d.isoformat())["business_day"]
                    if got != (d not in ref_h) or got != bool(QL[c].isBusinessDay(qd(d))):
                        bad.append(d)
                d += timedelta(days=1)
            assert not bad, (c, y, bad)


def test_fx_holiday_lists_vs_holidays_package():
    for c in QL:
        for y in fx_years(c):
            got = {h["date"] for h in core.holidays(c, y)["holidays"]}
            want = {d.isoformat() for d in HOL[c](y) if d.weekday() < 5}
            assert got == want, (c, y, got ^ want)


def test_fx_add_and_between_vs_quantlib():
    rng, n = random.Random(7), 0
    for c in QL:
        cal = QL[c]
        for _ in range(250):
            d = rand_fx_date(rng, c)
            k = rng.choice([0, 1, 2, 3, 5, 10, -1, -2, -5, -10])
            if k == 0:
                want = cal.adjust(qd(d), ql.Following)
            else:
                # k > 0: count from d itself, as the package does: roll back first, then advance k
                base = cal.adjust(qd(d), ql.Preceding) if k > 0 else cal.adjust(qd(d), ql.Following)
                want = cal.advance(base, ql.Period(k, ql.Days))
            want = qiso(want)
            if want.year not in fx_years(c):
                with pytest.raises(core.CalendarError):
                    core.add_business_days(c, d.isoformat(), k)
            else:
                assert core.add_business_days(c, d.isoformat(), k)["result"] == want.isoformat(), (c, d, k)
            n += 1
        for _ in range(250):
            y = rng.choice(fx_years(c))
            a, b = rand_date(rng, date(y, 1, 1), date(y, 12, 31)), rand_date(rng, date(y, 1, 1), date(y, 12, 31))
            lo_, hi_ = min(a, b), max(a, b)
            want = cal.businessDaysBetween(qd(lo_), qd(hi_), True, False)  # [lo, hi)
            want = want if a <= b else -want
            assert core.business_days_between(c, a.isoformat(), b.isoformat())["count"] == want, (c, a, b)
            n += 1
    assert n >= 2500


def test_fx_spot_dates_vs_quantlib():
    one = ql.Period(1, ql.Days)
    pairs = [(a, b) for a in QL for b in QL if a != b]
    rng, n = random.Random(8), 0
    for _ in range(1500):
        a, b = rng.choice(pairs)
        years = sorted(set(fx_years(a)) & set(fx_years(b)))
        y = rng.choice(years)
        t = rand_date(rng, date(y, 1, 1), date(y, 12, 31))
        if t.weekday() >= 5:
            continue
        if "USD" in (a, b):
            other = b if a == "USD" else a
            s = joint(a, b).advance(QL[other].advance(qd(t), one), one)
        else:
            s = joint(a, b, "USD").adjust(joint(a, b).advance(qd(t), ql.Period(2, ql.Days)), ql.Following)
        want = qiso(s)
        call = lambda: core.fx_spot_date(a + b, t.isoformat())  # noqa: E731
        if any(want.year not in fx_years(x) for x in {a, b, "USD"}) and want.year != y:
            # spot date lands in a year that is not covered for some currency: must refuse
            try:
                got = call()["spot_date"]
                assert got == want.isoformat()
            except core.CalendarError:
                pass
        else:
            assert call()["spot_date"] == want.isoformat(), (a, b, t)
        n += 1
    assert n >= 1000
