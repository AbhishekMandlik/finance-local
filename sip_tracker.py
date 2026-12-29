"""Local purchase ledger and dated mutual fund valuations."""
import csv
import io
import math
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.request import Request, urlopen

NAV_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
NAV_REFERENCE = "https://www.amfiindia.com/net-asset-value/nav-download"
FIELDS = ("date", "scheme_code", "amount", "units")
DATA = Path(__file__).resolve().parent / "artifacts"
LEDGER = DATA / "sip-tracker.sqlite3"
NAV_CACHE = DATA / "amfi-nav-cache.txt"
NAV_LOCK = threading.Lock()


def transaction(row):
    if not isinstance(row, dict) or set(row) != set(FIELDS):
        raise ValueError("Use date, scheme_code, amount and units.")
    try:
        day = date.fromisoformat(str(row["date"]))
        code = str(row["scheme_code"]).strip()
        amount, units = (Decimal(str(row[k]).strip()) for k in ("amount", "units"))
        if day > date.today() or not re.fullmatch(r"[0-9]{1,12}", code):
            raise ValueError
        if any(not x.is_finite() or not Decimal("0.00000001") <= x <= 10**12 for x in (amount, units)):
            raise ValueError
        return day.isoformat(), code, format(amount.normalize(), "f"), format(units.normalize(), "f")
    except (ValueError, InvalidOperation):
        raise ValueError("Use a valid date, numeric scheme code, and positive amount and units.") from None


def parse_csv(content):
    if not isinstance(content, str):
        raise ValueError("Choose a CSV file.")
    rows = csv.DictReader(io.StringIO(content.lstrip("\ufeff")), strict=True)
    if rows.fieldnames is None or sorted(rows.fieldnames) != sorted(FIELDS):
        raise ValueError("CSV headers must be date,scheme_code,amount,units.")
    parsed = []
    try:
        for row in rows:
            try:
                parsed.append(transaction(row))
            except ValueError as error:
                raise ValueError(f"CSV line {rows.line_num}: {error}") from None
            if len(parsed) > 5000:
                raise ValueError("Import up to 5,000 transactions at a time.")
    except csv.Error as error:
        raise ValueError(f"Invalid CSV near line {rows.line_num}.") from error
    if not parsed:
        raise ValueError("The CSV has no transactions.")
    return parsed


def connect():
    LEDGER.parent.mkdir(exist_ok=True)
    os.close(os.open(LEDGER, os.O_CREAT | os.O_WRONLY, 0o600))
    db = sqlite3.connect(LEDGER)
    db.execute("""CREATE TABLE IF NOT EXISTS purchases (
        id INTEGER PRIMARY KEY, date TEXT NOT NULL, scheme_code TEXT NOT NULL,
        amount TEXT NOT NULL, units TEXT NOT NULL, UNIQUE(date, scheme_code, amount, units)
    )""")
    return db


def record(rows):
    with closing(connect()) as db, db:
        db.executemany("INSERT OR IGNORE INTO purchases(date,scheme_code,amount,units) VALUES(?,?,?,?)", rows)
        return db.total_changes


def purchases():
    with closing(connect()) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM purchases ORDER BY date,id")]


def delete_purchase(row_id):
    if type(row_id) is not int or row_id <= 0:
        raise ValueError("Invalid transaction ID.")
    with closing(connect()) as db, db:
        if not db.execute("DELETE FROM purchases WHERE id=?", (row_id,)).rowcount:
            raise ValueError("Transaction was not found.")


def parse_nav(content):
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    navs = {}
    for line in content.splitlines():
        fields = line.split(";")
        if len(fields) not in (6, 8) or not fields[0].strip().isascii() or not fields[0].strip().isdigit():
            continue
        code, _, _, name, *plan, value, day = (field.strip() for field in fields)
        if plan:
            name = " · ".join(part for part in (name, *plan) if part and part != "-")
        try:
            d, m, y = day.split("-")
            when = date(int(y), months.index(m.title()) + 1, int(d))
            nav = Decimal(value)
            if not nav.is_finite() or not 0 < nav <= 10**9:
                continue
        except (ValueError, InvalidOperation):
            continue
        if code not in navs or when >= navs[code][2]:
            navs[code] = (name, nav, when)
    if not navs:
        raise ValueError("The AMFI response did not contain usable NAVs.")
    return navs


def latest_nav(refresh=False):
    """Fetch the public file as a whole; no scheme codes or transactions leave the machine."""
    with NAV_LOCK:
        cached = NAV_CACHE.exists()
        if cached and not refresh and time.time() - NAV_CACHE.stat().st_mtime < 3600:
            return parse_nav(NAV_CACHE.read_text(encoding="utf-8")), "Cached AMFI download"
        try:
            request = Request(NAV_URL, headers={"User-Agent": "FinanceLocal/1.0"})
            with urlopen(request, timeout=12) as response:
                raw = response.read(12_000_001)
            if len(raw) > 12_000_000:
                raise ValueError("AMFI file exceeds the download limit.")
            content = raw.decode("utf-8-sig")
            navs = parse_nav(content)
            NAV_CACHE.parent.mkdir(exist_ok=True)
            temporary = NAV_CACHE.with_suffix(".tmp")
            temporary.write_text(content, encoding="utf-8")
            temporary.replace(NAV_CACHE)
            return navs, "Latest AMFI download"
        except (OSError, ValueError):
            if cached:
                try:
                    return parse_nav(NAV_CACHE.read_text(encoding="utf-8")), "AMFI unavailable · using cached NAVs"
                except (OSError, ValueError):
                    pass
            return {}, "AMFI unavailable · NAVs could not be loaded"


def xirr(flows):
    """Annualized ACT/365 return for purchases followed by a final value.

    One sign change yields a unique root. Solve at log(1 + rate) for stability
    near -100% and for annualized returns over short holding periods.
    """
    dated = {}
    for day, amount in flows:
        dated[day] = dated.get(day, 0) + amount
    ordered = [(day, float(value)) for day, value in sorted(dated.items()) if value]
    first_positive = next((i for i, (_, value) in enumerate(ordered) if value > 0), 0)
    if first_positive == 0 or any(value < 0 for _, value in ordered[first_positive:]):
        return None
    pivot_day = ordered[first_positive - 1][0]
    terms = [((pivot_day - day).days / 365, value) for day, value in ordered]

    def balance(log_rate):
        # Normalize exponents by the largest exponent to avoid overflow.
        pivot = max(0, terms[0][0] * log_rate, terms[-1][0] * log_rate)
        return math.fsum(value * math.exp(years * log_rate - pivot) for years, value in terms)

    low, high = -36.0, 36.0
    if balance(low) < 0 or balance(high) > 0:
        return None
    for _ in range(100):
        mid = (low + high) / 2
        if balance(mid) > 0:
            low = mid
        else:
            high = mid
    return math.expm1((low + high) / 2)


def valuation(rows, navs, status, demo=False):
    holdings = {}
    for row in rows:
        holdings.setdefault(row["scheme_code"], []).append(row)
    schemes = []
    all_flows = []
    total_cost = total_value = Decimal(0)
    for code, group in holdings.items():
        cost = sum(Decimal(row["amount"]) for row in group)
        units = sum(Decimal(row["units"]) for row in group)
        scheme = {"scheme_code": code, "name": code, "invested": float(cost), "units": float(units)}
        total_cost += cost
        if code in navs:
            name, nav, as_of = navs[code]
            scheme.update(name=name, nav=float(nav), nav_date=as_of.isoformat())
            flows = [(date.fromisoformat(row["date"]), -Decimal(row["amount"])) for row in group]
            if all(day <= as_of for day, _ in flows):
                value = units * nav
                flows.append((as_of, value))
                scheme.update(value=float(value), xirr=xirr(flows))
                total_value += value
                all_flows.extend(flows[:-1])
        schemes.append(scheme)
    dates = {s.get("nav_date") for s in schemes}
    consolidated = len(dates) == 1 and all("value" in scheme for scheme in schemes)
    result = {
        "action": "sip_tracker", "demo": demo, "nav_status": status,
        "invested": float(total_cost), "schemes": schemes, "transactions": rows,
    }
    if consolidated:
        as_of = dates.pop()
        result.update(value=float(total_value), nav_date=as_of,
                      xirr=xirr([*all_flows, (date.fromisoformat(as_of), total_value)]))
    elif schemes:
        result["note"] = "A combined value and XIRR need usable NAVs for all schemes on the same date. Check the individual dates and values below."
    if not demo:
        result["reference"] = NAV_REFERENCE
    return result


def report(refresh=False, demo=False):
    if demo:
        end = date(2026, 12, 15)
        rows = [
            {"date": (end - timedelta(days=days)).isoformat(), "scheme_code": code, "amount": "5000", "units": units}
            for code, days, units in (("900001", 365, "100"), ("900001", 183, "95"), ("900002", 275, "200"))
        ]
        return valuation(rows, {"900001": ("Example Equity Fund", Decimal("58.25"), end),
                                "900002": ("Example Debt Fund", Decimal("26.15"), end)},
                         "Synthetic NAVs · example only", demo=True)
    rows = purchases()
    navs, status = latest_nav(refresh) if rows else ({}, "Add a contribution to look up its NAV.")
    return valuation(rows, navs, status)
