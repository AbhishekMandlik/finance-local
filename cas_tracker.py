"""Local CAS preview, confirmation and statement-period portfolio accounting."""
import base64
import binascii
import csv
import hmac
import io
import json
import re
import secrets
import threading
import time
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sip_tracker import connect, xirr

MAX_PDF = 12 * 1024 * 1024
MAX_REQUEST = (MAX_PDF * 4 // 3) + 4096
LOCK = threading.Lock()
PARSE_LOCK = threading.Lock()
PREVIEW = None
ZERO = Decimal(0)
UNITS_TOLERANCE = Decimal("0.005")
CASH_TOLERANCE = Decimal("0.01")
PURCHASES = {"PURCHASE", "PURCHASE_SIP"}
SWITCHES = {"SWITCH_IN", "SWITCH_OUT"}
CASH_OUT = PURCHASES | {"SWITCH_IN"}
CASH_IN = {"REDEMPTION", "SWITCH_OUT", "DIVIDEND_PAYOUT"}
NON_CASH = {"DIVIDEND_REINVEST", "BONUS"}
ISIN = re.compile(r"INF[A-Z0-9]{8}[0-9]")
PRIVATE_LABEL = re.compile(
    r"@|\b[A-Z]{5}[0-9]{4}[A-Z]\b|\b(?:PAN|folio|mobile|phone|e-?mail)\s*[:#/]"
    r"|(?<!\d)(?:\+91[ .-]*)?(?:[0-9][ .()/-]*){10}(?!\d)",
    re.I,
)


def public_scheme_name(name, investor, folio):
    if PRIVATE_LABEL.search(name):
        return "Scheme name withheld"
    for value in (investor.get("email"), investor.get("mobile"), folio.get("PAN"), folio.get("folio")):
        if not value or len(value.strip()) < 3:
            continue
        pattern = re.escape(value.strip())
        if re.search(r"(?<!\w)" + pattern + r"(?!\w)", name, re.I):
            return "Scheme name withheld"
        digits = re.sub(r"\D", "", value)
        if value == folio.get("folio") and len(digits) >= 5 and digits in re.sub(r"\D", "", name):
            return "Scheme name withheld"
    return name


def number(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("The statement contains an invalid numeric field.") from None
    if not amount.is_finite() or abs(amount) > 10**15:
        raise ValueError("The statement contains an invalid numeric field.")
    return amount


def iso_date(value):
    value = str(value)
    for pattern in ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            pass
    raise ValueError("A statement date could not be read.")


def normalized_statement(data):
    if data.get("file_type") not in ("CAMS", "KFINTECH") or data.get("cas_type") != "DETAILED":
        raise ValueError("Choose an original detailed CAMS or KFintech statement with transaction history.")
    period = data["statement_period"]
    start, end = iso_date(period["from"]), iso_date(period["to"])
    if start > end:
        raise ValueError("The statement dates are out of order.")
    parser_warnings = data.get("parse_warnings") or []
    warning_count = len(parser_warnings)
    matched = set()
    funds = []
    investor = data.get("investor_info") or {}
    for folio in data["folios"]:
        for scheme in folio["schemes"]:
            name = scheme["scheme"].strip()
            # Use raw parser warning text only to identify the affected scheme.
            # Never return or store that text, folio identifiers, or investor details.
            label = f"{name!r} [{scheme.get('rta_code', '')}]:"
            warning_ids = {index for index, warning in enumerate(parser_warnings) if warning.startswith(label)}
            matched.update(warning_ids)
            warnings = ["The PDF parser flagged this scheme’s transaction balances. Check the statement."] if warning_ids else []
            opened, closed = number(scheme["open"]), number(scheme["close"])
            if opened < 0 or closed < 0:
                warnings.append("The statement shows a negative unit balance.")
            if opened != 0:
                warnings.append("This scheme starts with units already held. Earlier cash flows are missing.")
            nav = scheme.get("valuation") or {}
            as_of = iso_date(nav["date"]) if nav.get("date") else None
            stated_value = number(nav["value"]) if nav.get("value") is not None else None
            if stated_value is not None and stated_value < 0:
                stated_value = None
                warnings.append("The stated ending value is invalid.")
            rows = []
            running = opened
            for transaction in scheme["transactions"]:
                kind = transaction["type"]
                day = iso_date(transaction["date"])
                units = number(transaction["units"]) if transaction.get("units") is not None else ZERO
                amount = number(transaction["amount"]) if transaction.get("amount") is not None else None
                running += units
                if not start <= day <= end or running < -UNITS_TOLERANCE:
                    warnings.append("A transaction falls outside the statement period or creates a negative running balance.")
                if transaction.get("balance") is not None and abs(running - number(transaction["balance"])) > UNITS_TOLERANCE:
                    warnings.append("A printed running unit balance does not reconcile.")
                if kind in CASH_OUT or kind in CASH_IN:
                    if amount is None or amount == 0 or (
                        kind in CASH_OUT and units <= 0
                        or kind in {"REDEMPTION", "SWITCH_OUT"} and units >= 0
                        or kind == "DIVIDEND_PAYOUT" and units != 0
                    ):
                        warnings.append("A purchase, sale, switch or distribution has missing or inconsistent amounts or units.")
                elif kind not in NON_CASH:
                    warnings.append("Return calculation does not support one of the transaction categories.")
                    kind = "UNSUPPORTED"
                elif units <= 0:
                    warnings.append("A non-cash transaction has missing or inconsistent units.")
                rows.append({"date": day, "type": kind, "amount": str(abs(amount)) if amount is not None else None,
                             "units": str(units)})
            if abs(running - closed) > UNITS_TOLERANCE:
                warnings.append("Imported units do not reconcile to the closing unit balance.")
            if closed > 0 and (as_of is None or stated_value in (None, ZERO)):
                warnings.append("The statement does not have a usable valuation for this holding.")
            if closed > 0 and as_of and rows and as_of < max(row["date"] for row in rows):
                warnings.append("The stated valuation predates a recorded transaction.")
            isin = scheme.get("isin") or ""
            funds.append({
                "name": public_scheme_name(name, investor, folio),
                "isin": isin if ISIN.fullmatch(isin) else None, "opening_units": str(opened),
                "closing_units": str(closed), "valuation_date": as_of,
                "stated_value": str(stated_value) if stated_value is not None else None,
                "transactions": rows, "warnings": list(dict.fromkeys(warnings)),
            })
    if not funds:
        raise ValueError("No mutual fund schemes were detected in this detailed statement.")
    return {
        "issuer": data["file_type"], "start": start, "end": end, "funds": funds,
        "parser_warning_count": warning_count,
        "unmatched_warning_count": warning_count - len(matched),
    }


def parse_pdf(payload):
    encoded, password = payload.get("pdf"), payload.get("password", "")
    if not isinstance(encoded, str) or not isinstance(password, str) or len(password) > 256:
        raise ValueError("Choose a PDF and enter its password if needed.")
    try:
        pdf = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("The PDF could not be read.") from None
    if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_PDF:
        raise ValueError("Choose a PDF up to 12 MB.")
    try:
        from casparser import read_cas_pdf
    except ImportError:
        raise ValueError("Install the optional local parser with pip install -r requirements-cas.txt.") from None
    try:
        # PDFium should not parse two documents concurrently in this process.
        with PARSE_LOCK:
            statement = read_cas_pdf(io.BytesIO(pdf), password, sort_transactions=False)
    except Exception:
        # Parser exceptions can include statement text. Return a fixed, safe message.
        raise ValueError("Could not open the statement. Check its password and use the original detailed CAMS or KFintech PDF.") from None
    try:
        return normalized_statement(statement.model_dump(mode="json", by_alias=True))
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, ValueError):
            raise
        raise ValueError("The statement did not contain the fields needed for a detailed import.") from None


def cash_flows(rows, *, include_switches):
    flows = []
    for row in rows:
        kind = row["type"]
        if row["amount"] is None or kind in SWITCHES and not include_switches:
            continue
        if kind in CASH_OUT or kind in CASH_IN:
            amount = number(row["amount"])
            flows.append((date.fromisoformat(row["date"]), -amount if kind in CASH_OUT else amount))
    return flows


def calculation_details(rows, valuation_date, value, reasons, *, include_switches):
    inputs, excluded = [], []
    for row in rows:
        flow = cash_flows([row], include_switches=include_switches)
        if flow:
            _, amount = flow[0]
            inputs.append({"date": row["date"], "type": row["type"], "amount": str(amount)})
            continue
        if row["type"] in SWITCHES and not include_switches:
            why = "Internal transfer. If the switch legs do not reconcile, portfolio XIRR is withheld."
        elif row["amount"] is None:
            why = "No cash amount recorded."
        else:
            why = "The row is outside the supported external cash-flow categories."
        excluded.append({**row, "reason": why})
    if valuation_date is not None and value is not None:
        inputs.append({"date": valuation_date, "type": "TERMINAL_VALUE", "amount": str(value)})
    return {"inputs": sorted(inputs, key=lambda row: row["date"]), "excluded": excluded, "reasons": reasons}


def money(amount):
    return float(round(amount, 2))


def dashboard(statement, *, include_rows=False):
    details = []
    all_rows = []
    switches = defaultdict(lambda: ZERO)
    terminal = ZERO
    valuation_dates = set()
    warnings = []
    for fund in statement["funds"]:
        rows = fund["transactions"]
        all_rows.extend(rows)
        for row in rows:
            if row["type"] in SWITCHES and row["amount"] is not None:
                signed = number(row["amount"]) if row["type"] == "SWITCH_OUT" else -number(row["amount"])
                switches[row["date"]] += signed
        closed = number(fund["closing_units"])
        value = ZERO if closed == 0 else (
            number(fund["stated_value"]) if fund["stated_value"] is not None else None
        )
        if closed < 0 or (closed > 0 and (value is None or value <= 0)):
            value = None
        if closed > 0:
            valuation_dates.add(fund["valuation_date"])
        if value is not None:
            terminal += value
        flows = cash_flows(rows, include_switches=True)
        rate = None
        fund_reasons = list(fund["warnings"])
        if not fund_reasons and value is not None and fund["valuation_date"]:
            end = date.fromisoformat(fund["valuation_date"])
            if all(day <= end for day, _ in flows):
                rate = xirr([*flows, (end, value)])
        if rate is None and not fund_reasons:
            fund_reasons.append(
                "A usable dated terminal value is required and must follow the inputs."
                if not fund["valuation_date"] or value is None or any(
                    day.isoformat() > fund["valuation_date"] for day, _ in flows
                ) else "The dated cash flows have no supported unique XIRR in the current calculator."
            )
        details.append({
            "name": fund["name"], "isin": fund["isin"], "units": fund["closing_units"],
            "opening_units": fund["opening_units"], "valuation_date": fund["valuation_date"],
            "value": money(value) if value is not None else None, "xirr": rate,
            "transaction_count": len(rows), "warnings": fund["warnings"],
            "calculation": calculation_details(rows, fund["valuation_date"], value, fund_reasons,
                                               include_switches=True),
            **({"transactions": rows} if include_rows else {}),
        })
    if statement["parser_warning_count"] and not statement["unmatched_warning_count"] and not any(
        fund["warnings"] for fund in details
    ):
        warnings.append("The PDF parser flagged the statement. Portfolio figures require review.")
    if statement["unmatched_warning_count"]:
        warnings.append("The parser reported an issue that could not be assigned to a scheme. Check the complete PDF.")
    if len(valuation_dates) > 1 or None in valuation_dates or any(fund["value"] is None for fund in details):
        warnings.append("A combined value requires statement valuations for all open holdings on the same date.")
    if any(abs(net) > CASH_TOLERANCE for net in switches.values()):
        warnings.append("Switch-ins and switch-outs do not offset on the same date. Portfolio XIRR is withheld.")
    if any(fund["warnings"] for fund in details):
        warnings.append("Portfolio XIRR is withheld while any scheme has a reconciliation or coverage warning.")
    flows = cash_flows(all_rows, include_switches=False)
    invested = -sum((amount for _, amount in flows if amount < 0), ZERO)
    withdrawn = sum((amount for _, amount in flows if amount > 0), ZERO)
    as_of = next(iter(valuation_dates), statement["end"])
    has_value = len(valuation_dates) <= 1 and as_of is not None and all(f["value"] is not None for f in details)
    terminal_date = date.fromisoformat(as_of) if has_value else None
    if terminal_date and any(day > terminal_date for day, _ in flows):
        warnings.append("The valuation predates an external cash flow. Portfolio XIRR is withheld.")
    rate = xirr([*flows, (terminal_date, terminal)]) if terminal_date and not warnings else None
    if rate is None and not warnings:
        warnings.append("The dated cash flows have no supported unique XIRR in the current calculator.")
    if has_value and terminal > 0 and not statement["parser_warning_count"]:
        for fund in details:
            fund["allocation_percent"] = round(fund["value"] / float(terminal) * 100, 2)
    return {
        "issuer": statement["issuer"], "start": statement["start"], "end": statement["end"],
        "funds": details, "invested": money(invested), "withdrawn": money(withdrawn),
        "value": money(terminal) if has_value and not statement["parser_warning_count"] else None,
        "valuation_date": as_of if has_value and not statement["parser_warning_count"] else None,
        "xirr": rate, "warnings": warnings,
        "calculation": calculation_details(
            all_rows, as_of if has_value and not statement["parser_warning_count"] else None,
            terminal, warnings, include_switches=False,
        ),
    }


def read_benchmark_navs(content):
    if not isinstance(content, str) or len(content) > 250_000:
        raise ValueError("Choose one NAV CSV up to 250 KB.")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if reader.fieldnames != ["date", "nav"]:
        raise ValueError("The NAV CSV needs two columns: date,nav.")
    navs = {}
    for row in reader:
        if set(row) != {"date", "nav"} or not row["date"] or not row["nav"]:
            raise ValueError("Each NAV row needs one date and one NAV.")
        day = iso_date(row["date"].strip())
        nav = number(row["nav"].strip())
        if nav <= 0 or day in navs:
            raise ValueError("NAVs must be positive and dates must be unique.")
        navs[day] = nav
    return navs


def benchmark_comparison(portfolio, navs):
    """Replay external cash flows at exact dated NAVs in one hypothetical fund."""
    if portfolio["xirr"] is None or portfolio["valuation_date"] is None:
        return {"reason": "The statement needs reconciled cash flows and a usable dated valuation before comparison.",
                "details": portfolio["warnings"]}
    calculation = portfolio["calculation"]
    inputs = [row for row in calculation["inputs"] if row["type"] != "TERMINAL_VALUE"]
    end = portfolio["valuation_date"]
    missing = sorted(({row["date"] for row in inputs} | {end}) - navs.keys())
    if missing:
        return {"reason": "An exact-date NAV is missing. No nearby or future NAV was substituted.", "details": missing}
    units = ZERO
    rows = []
    flows = []
    for row in sorted(inputs, key=lambda item: (item["date"], number(item["amount"]) > 0)):
        day = row["date"]
        amount = number(row["amount"])
        change = -amount / navs[day]
        new_units = units + change
        if new_units < -Decimal("0.000000000000000001"):
            return {"reason": "A withdrawal would exceed the hypothetical index holding.", "details": [day]}
        units = max(ZERO, new_units)
        rows.append({"date": day, "type": row["type"], "amount": str(amount),
                     "nav": str(navs[day]), "unit_change": str(change), "units": str(units)})
        flows.append((date.fromisoformat(day), amount))
    terminal = units * navs[end]
    rate = xirr([*flows, (date.fromisoformat(end), terminal)])
    return {"valuation_date": end, "actual_value": portfolio["value"], "actual_xirr": portfolio["xirr"],
            "index_value": money(terminal), "index_xirr": rate, "ending_nav": str(navs[end]),
            "ending_units": str(units), "rows": rows, "excluded": calculation["excluded"]}


DEMO_NAV_CSV = """date,nav
2025-12-01,100
2026-02-01,104
2026-04-01,108
2026-12-01,115
"""


def storage(db):
    db.execute("CREATE TABLE IF NOT EXISTS cas_snapshot (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL)")


def operation(payload):
    global PREVIEW
    if not isinstance(payload, dict):
        raise ValueError("Expected a statement import request.")
    action = payload.get("operation")
    if action in ("preview", "demo"):
        if action == "demo":
            portfolio = dashboard(demo_statement(), include_rows=True)
            return {"preview": portfolio, "demo": True,
                    "comparison": benchmark_comparison(portfolio, read_benchmark_navs(DEMO_NAV_CSV))}
        statement = parse_pdf(payload)
        token = secrets.token_urlsafe(24)
        preview = dashboard(statement, include_rows=True)
        with LOCK:
            PREVIEW = (token, time.monotonic() + 900, statement)
        return {"preview": preview, "token": token}
    if action == "discard":
        with LOCK:
            PREVIEW = None
        return {"discarded": True}
    if action == "confirm":
        with LOCK:
            token = payload.get("token")
            if (not isinstance(token, str) or PREVIEW is None or time.monotonic() >= PREVIEW[1]
                    or not hmac.compare_digest(token, PREVIEW[0])):
                raise ValueError("The preview expired or changed. Open the statement again.")
            statement = PREVIEW[2]
            with closing(connect()) as db, db:
                storage(db)
                db.execute("INSERT OR REPLACE INTO cas_snapshot(id,data) VALUES(1,?)",
                           (json.dumps(statement, ensure_ascii=False),))
            PREVIEW = None
        return {"portfolio": dashboard(statement), "saved": True}
    if action in ("view", "clear", "compare"):
        with closing(connect()) as db, db:
            storage(db)
            if action == "clear":
                db.execute("DELETE FROM cas_snapshot WHERE id=1")
                return {"cleared": True}
            row = db.execute("SELECT data FROM cas_snapshot WHERE id=1").fetchone()
        portfolio = dashboard(json.loads(row[0])) if row else None
        if action == "compare":
            if portfolio is None:
                raise ValueError("Save a statement before comparing it.")
            return {"comparison": benchmark_comparison(portfolio, read_benchmark_navs(payload.get("nav_csv")))}
        return {"portfolio": portfolio}
    raise ValueError("Unknown statement action.")


def demo_statement():
    def txn(day, kind, amount, units):
        return {"date": day, "type": kind, "amount": amount, "units": units}

    return {
        "issuer": "Synthetic example", "start": "2025-12-01", "end": "2026-12-01",
        "parser_warning_count": 0, "unmatched_warning_count": 0,
        "funds": [
            {"name": "Example Equity Fund", "isin": None, "opening_units": "0",
             "closing_units": "150", "valuation_date": "2026-12-01", "stated_value": "18750",
             "warnings": [], "transactions": [
                 txn("2025-12-01", "PURCHASE_SIP", "20000", "200"),
                 txn("2026-04-01", "REDEMPTION", "3100", "-25"),
                 txn("2026-06-01", "SWITCH_OUT", "3000", "-25"),
             ]},
            {"name": "Example Bond Fund", "isin": None, "opening_units": "0",
             "closing_units": "180", "valuation_date": "2026-12-01", "stated_value": "9700",
             "warnings": [], "transactions": [
                 txn("2026-02-01", "PURCHASE", "6000", "120"),
                 txn("2026-06-01", "SWITCH_IN", "3000", "60"),
             ]},
        ],
    }
