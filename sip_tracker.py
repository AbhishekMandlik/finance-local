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
from http.client import HTTPException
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


NAV_DOWNLOAD_MESSAGES = {
    "downloaded": "AMFI download completed.",
    "cache_used": "Using cached AMFI NAVs. No new download was requested.",
    "failed_using_cache": "AMFI refresh failed. Using the last cached NAVs.",
    "failed_no_cache": "AMFI refresh failed. No usable cached NAVs are available.",
    "not_requested": "Add a contribution to look up its NAV.",
    "synthetic": "Synthetic NAVs · example only",
}


def nav_download_status(code):
    # The server awaits the download or its failure before returning a report.
    return {"code": code, "pending": False, "message": NAV_DOWNLOAD_MESSAGES[code]}


def latest_nav(refresh=False):
    """Fetch the public file as a whole; no scheme codes or transactions leave the machine."""
    with NAV_LOCK:
        cached = NAV_CACHE.exists()
        if cached and not refresh:
            try:
                if time.time() - NAV_CACHE.stat().st_mtime < 3600:
                    return parse_nav(NAV_CACHE.read_text(encoding="utf-8")), nav_download_status("cache_used")
            except (OSError, ValueError):
                pass
        try:
            request = Request(NAV_URL, headers={"User-Agent": "FinanceLocal/1.0"})
            with urlopen(request, timeout=12) as response:
                raw = response.read(12_000_001)
            if len(raw) > 12_000_000:
                raise ValueError("AMFI file exceeds the download limit.")
            content = raw.decode("utf-8-sig")
            navs = parse_nav(content)
        except (HTTPException, OSError, ValueError):
            if cached:
                try:
                    return parse_nav(NAV_CACHE.read_text(encoding="utf-8")), nav_download_status("failed_using_cache")
                except (OSError, ValueError):
                    pass
            return {}, nav_download_status("failed_no_cache")

        status = nav_download_status("downloaded")
        try:
            NAV_CACHE.parent.mkdir(exist_ok=True)
            temporary = NAV_CACHE.with_suffix(".tmp")
            temporary.write_text(content, encoding="utf-8")
            temporary.replace(NAV_CACHE)
        except OSError:
            status["message"] = "AMFI download completed. The local cache could not be saved."
        return navs, status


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

    if balance(0) == 0:
        return 0.0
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


def gain_metrics(value, invested):
    gain = value - invested
    return {
        "gain_inr": float(round(gain, 2)),
        "simple_gain_percent": float(round(gain * 100 / invested, 2)),
    }


def annualized_metrics(purchases, as_of, value):
    if all(day == as_of for day, _ in purchases):
        return {
            "xirr": None,
            "xirr_issue": {
                "code": "no_elapsed_time",
                "message": "XIRR is unavailable because all purchases and the NAV are on the same date. A zero simple gain does not imply a zero annualized return.",
                "date": as_of.isoformat(),
            },
        }
    rate = xirr([*purchases, (as_of, value)])
    if rate is None:
        return {
            "xirr": None,
            "xirr_issue": {
                "code": "no_supported_rate",
                "message": "XIRR is unavailable because the dated cash flows do not produce a rate within the calculator's supported range.",
            },
        }
    return {"xirr": rate}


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
            last_purchase = max(day for day, _ in flows)
            if last_purchase > as_of:
                scheme["valuation_issue"] = {
                    "code": "nav_before_purchase",
                    "message": "Value, gain and XIRR are unavailable because the NAV predates a recorded purchase. A NAV on or after the latest purchase is needed.",
                    "nav_date": as_of.isoformat(),
                    "latest_purchase_date": last_purchase.isoformat(),
                }
            else:
                value = units * nav
                scheme.update(value=float(value), **annualized_metrics(flows, as_of, value),
                              **gain_metrics(value, cost))
                total_value += value
                all_flows.extend(flows)
        else:
            scheme["valuation_issue"] = {
                "code": "nav_missing",
                "message": (
                    "The AMFI download completed, but its file had no usable NAV for this scheme. Value, gain and XIRR are unavailable."
                    if status["code"] == "downloaded"
                    else "Value, gain and XIRR are unavailable because this scheme has no usable NAV."
                ),
            }
        schemes.append(scheme)
    dates = {s.get("nav_date") for s in schemes}
    consolidated = len(dates) == 1 and all("value" in scheme for scheme in schemes)
    result = {
        "action": "sip_tracker", "demo": demo, "nav_status": status["message"],
        "nav_download": status,
        "invested": float(total_cost), "schemes": schemes, "transactions": rows,
    }
    if rows:
        last_day = max(row["date"] for row in rows)
        last_rows = [row for row in rows if row["date"] == last_day]
        result["contribution_summary"] = {
            "count": len(rows),
            "first_date": min(row["date"] for row in rows),
            "latest_date": last_day,
            "latest_day_count": len(last_rows),
            "latest_day_total": float(sum(Decimal(row["amount"]) for row in last_rows)),
            "latest_day_amounts": [float(Decimal(row["amount"])) for row in last_rows],
        }
    if consolidated:
        as_of = dates.pop()
        result.update(value=float(total_value), nav_date=as_of,
                      **annualized_metrics(all_flows, date.fromisoformat(as_of), total_value),
                      **gain_metrics(total_value, total_cost))
    elif schemes:
        issue = next((scheme["valuation_issue"] for scheme in schemes
                      if scheme.get("valuation_issue", {}).get("code") == "nav_before_purchase"), None)
        if issue is None:
            issue = next((scheme["valuation_issue"] for scheme in schemes if "valuation_issue" in scheme), None)
        if issue is None:
            issue = {
                "code": "nav_dates_differ",
                "message": "Combined value, gain and XIRR are unavailable because the schemes have different NAV dates. The scheme-level valuations still apply on their respective dates.",
            }
        result["valuation_issue"] = issue
        result["note"] = issue["message"]
    if not demo:
        result["reference"] = NAV_REFERENCE
    return result


LATEST_CONTRIBUTION = re.compile(
    r"\b(?:most recent|latest|last) (?:sip )?(?:contribution|purchase|debit|instalment|installment)\b", re.I
)


def tracker_login_question(question):
    return bool(
        re.search(r"\b(?:log[ -]?in|sign[ -]?in|log(?:ged)? (?:in|out)|sign(?:ed)? (?:in|out))\b", question, re.I)
        and re.search(r"\b(?:tracker|money invested|invested amount|portfolio|nav|xirr)\b", question, re.I)
    )


def tracker_report_explanation(text, report):
    issue = report.get("valuation_issue", {})
    scheme_missing_nav = issue.get("code") == "nav_missing" or any(
        scheme.get("valuation_issue", {}).get("code") == "nav_missing"
        for scheme in report.get("schemes", [])
    )
    if scheme_missing_nav and (
        re.search(r"\b(?:write|wrote|written)\b[^.!?]*\boff\b", text)
        or (re.search(r"\bwhy\b", text) and re.search(
            r"\b(?:fund|scheme|holding)\b.*\b(?:visible|listed|scheme code|blank|no valuation|no value)\b", text
        ))
    ):
        return (
            "The fund stays visible because its purchase is recorded in your ledger. "
            "The tracker has no usable NAV for that scheme, so its current value, gain and XIRR are unavailable. "
            "The blank valuation does not mean the holding is worth zero or has been written off."
        )

    if LATEST_CONTRIBUTION.search(text):
        rows = report.get("transactions", [])
        if not rows:
            return "There are no recorded contributions to report."
        latest_date = max(row["date"] for row in rows)
        latest = [row for row in rows if row["date"] == latest_date]
        if len(latest) > 1:
            return (f"There are {len(latest)} contributions recorded for {latest_date}, the latest date. "
                    "The ledger records dates only, so it cannot tell which entry came last that day.")
        amount = Decimal(latest[0]["amount"])
        return f"Your latest recorded contribution was ₹{amount:,.2f} on {latest_date}."

    if (
        re.search(r"\bnav\b", text) and re.search(
            r"\b(?:rise|rose|grow|grew|growth|change|performance|increase|decline|fall|fell)\b", text
        ) and re.search(r"\b(?:xirrs?|simple gain|personal return)\b", text)
        or re.search(r"\bfund(?: itself)? (?:performed|performance|return)\b", text)
    ):
        return (
            "This report does not contain the earlier NAV needed to measure the fund's price change. "
            "Simple gain compares your holdings' value with your contributions, and personal XIRR "
            "annualizes the return on your dated cash flows. To measure the fund's NAV change, "
            "compare NAVs for the same scheme and option on two dates."
        )

    if (re.search(r"\b(?:xirr|annual(?:ized|ised)? return)\b", text)
            and re.search(r"\b(?:zero|blank|unavailable)\b|(?<![0-9.])0(?:\.0+)?%", text)):
        if report.get("xirr") == 0:
            return (
                "The tracker calculated a 0% annualized XIRR from the dated contributions and ending value. "
                "There was elapsed time, so this is a calculated return. A blank XIRR means the rate is unavailable."
            )
        issue = report.get("xirr_issue") or report.get("valuation_issue")
        if report.get("xirr") is None and issue:
            if issue["code"] == "no_elapsed_time" and report.get("gain_inr"):
                gain = report["gain_inr"]
                direction = "gain" if gain > 0 else "loss"
                return (
                    f"The tracker shows a simple {direction} of ₹{abs(gain):,.2f}. "
                    "Leave annualized XIRR blank because the purchases and NAV are on the same date "
                    "and no time has elapsed. A simple gain or loss can still be shown."
                )
            return issue["message"]

    if issue.get("code") == "nav_before_purchase" and re.search(r"\b(?:which|what) date\b", text):
        return (
            f"You need a usable NAV dated {issue['latest_purchase_date']} or later. "
            f"The available NAV is from {issue['nav_date']}, before the newest purchase."
        )

    if re.search(r"\b(?:gain|profit|loss) in rupees\b", text):
        if "gain_inr" in report:
            gain = report["gain_inr"]
            label = "loss" if gain < 0 else "gain"
            return (
                f"The tracker shows a ₹{abs(gain):,.2f} {label} as of {report['nav_date']}. "
                "It is the difference between the dated holdings value and your recorded contributions."
            )
        if issue:
            return issue["message"]
    return None


def tracker_explanation(question, report=None):
    """Return stable explanations for questions the tracker can answer exactly."""
    if report is not None and tracker_login_question(question):
        message = "The SIP tracker hasn't checked your login status."
        issue = report.get("valuation_issue")
        status = report.get("nav_download", {})
        if issue:
            return f"{message} {issue['message']}"
        if status.get("message"):
            return f"{message} {status['message']}"
        return message
    text = question.lower()
    if report is not None:
        explanation = tracker_report_explanation(text, report)
        if explanation:
            return explanation
    if re.search(r"\b(?:redeem|redemption|sell|sale)\b", text) and (
        re.search(r"\b(?:which|what) nav\b", text)
        or re.search(r"\b(?:historical|shown|reported)\b.*\b(?:gain|loss)\b|\b(?:gain|loss)\b.*\b(?:historical|shown|reported)\b", text)
    ):
        return (
            "The gain or loss shown is based on the tracker’s dated NAV and does not determine the result when you sell. "
            "Redemption uses the applicable NAV for the scheme, based on when the fund receives a valid request "
            "and its cut-off rules. Check the redemption confirmation for the NAV actually applied and any deductions."
        )
    if (
        re.search(r"\bxirrs?\b", text) and re.search(
            r"\b(?:project(?:ion|ed|ing)?|forecast|next (?:\w+ ){0,2}years?|future (?:return|performance)|set the exact return)\b",
            text,
        )
        or report is not None and re.search(r"\b(?:this|that|same)\b.*\bnext year(?:'s)?\b.*\b(?:return|percentage|rate)\b", text)
    ):
        return (
            "XIRR summarizes past dated contributions and the ending value. "
            "Use a separately chosen assumed annual return for a projection because future fund returns can differ. "
            "The projection illustrates what would happen under that assumption."
        )
    if (
        re.search(r"\b(?:tracker|valuation|nav|portfolio value|shown value|current value|this screen)\b", text)
        and re.search(r"\b(?:payout|proceeds|bank (?:account|statement|will receive)|credited)\b", text)
    ):
        return (
            "The tracker shows the value of recorded units at the displayed NAV date. "
            "Your actual redemption payout depends on the NAV applicable to the sale, "
            "the units redeemed, and any deductions. Use the redemption confirmation "
            "to reconcile the amount credited to your bank."
        )
    if re.search(r"\bxirrs?\b", text) and re.search(
        r"\b(?:simple gain|gain percentage|gain percent|timing|contribution dates?|annualize[ds]?|annualisation|annualization)\b",
        text,
    ):
        return (
            "Simple gain compares the current value with total contributions without using their dates. "
            "XIRR is an annualized return that uses the amount and date of each contribution "
            "and the ending valuation date. A recent contribution had less time invested, "
            "which can make these measures differ; the direction depends on the cash flows and ending value."
        )
    return None


def report(refresh=False, demo=False):
    if demo:
        end = date(2026, 12, 15)
        rows = [
            {"date": (end - timedelta(days=days)).isoformat(), "scheme_code": code, "amount": "5000", "units": units}
            for code, days, units in (("900001", 365, "100"), ("900001", 183, "95"), ("900002", 275, "200"))
        ]
        return valuation(rows, {"900001": ("Example Equity Fund", Decimal("58.25"), end),
                                "900002": ("Example Debt Fund", Decimal("26.15"), end)},
                         nav_download_status("synthetic"), demo=True)
    rows = purchases()
    navs, status = latest_nav(refresh) if rows else ({}, nav_download_status("not_requested"))
    return valuation(rows, navs, status)
