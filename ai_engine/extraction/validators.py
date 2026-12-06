import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    "de": 12, "no": 11, "oc": 10, "se": 9, "au": 8, "ju": 6,
}


def clean_ocr_text_artifacts(raw: str) -> str:
    """
    Cleans up common OCR character confusions in date strings:
    - In concatenated dates like '12De2o26' -> '12 De 2026', '21Apr2025' -> '21 Apr 2025'.
    """
    if not raw:
        return ""
    text = raw.strip()

    m = re.match(r"^(\d{1,2})\s*([A-Za-z]{2,9})\s*([0-9A-Za-z]{4})$", text)
    if m:
        day, mon, yr = m.group(1), m.group(2), m.group(3)
        yr_clean = yr.replace('o', '0').replace('O', '0').replace('z', '2').replace('Z', '2')
        return f"{day} {mon} {yr_clean}"

    text = re.sub(r"\b2[oO]2(\d)\b", r"202\1", text)
    return text


def parse_and_validate_date(raw_date_str: str) -> Tuple[Optional[str], bool, Optional[str]]:
    """
    Parses a date string and checks for ambiguity according to Section 3.4:
    - Dates -> YYYY-MM-DD only when source text is unambiguous.
    - Ambiguous dates (e.g. 05/06/26 or 01/02/2026) -> (None, True, warning).
    Returns: (iso_date_or_none, is_ambiguous, warning_message_or_none)
    """
    if not raw_date_str:
        return None, False, None

    clean = clean_ocr_text_artifacts(raw_date_str)

    # ISO Format: YYYY-MM-DD
    m_iso = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", clean)
    if m_iso:
        y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        try:
            dt = datetime(y, m, d)
            return dt.strftime("%Y-%m-%d"), False, None
        except ValueError:
            return None, False, f"Invalid calendar date: {clean}"

    # Textual month formats: e.g. "21 Apr 2025", "12 De 2026"
    m_ocr = re.match(r"^(\d{1,2})\s*([A-Za-z]{2,9})\s*(\d{4})$", clean)
    if m_ocr:
        day_str, mon_str, yr_str = m_ocr.group(1), m_ocr.group(2).lower(), m_ocr.group(3)
        month_num = None
        for k, v in MONTH_MAP.items():
            if mon_str.startswith(k):
                month_num = v
                break
        if month_num:
            try:
                dt = datetime(int(yr_str), month_num, int(day_str))
                return dt.strftime("%Y-%m-%d"), False, None
            except ValueError:
                pass

    for fmt in (
        "%d %b %Y", "%d %B %Y",
        "%d-%b-%Y", "%d-%B-%Y",
        "%b %d, %Y", "%B %d, %Y",
        "%b %d %Y", "%B %d %Y",
        "%d %b %y", "%d %B %y",
    ):
        try:
            dt = datetime.strptime(clean, fmt)
            return dt.strftime("%Y-%m-%d"), False, None
        except ValueError:
            pass

    # Slash or dot separated: e.g. 05/06/2026
    m_slash = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})$", clean)
    if m_slash:
        p1, p2, yr = int(m_slash.group(1)), int(m_slash.group(2)), int(m_slash.group(3))
        if 1 <= p1 <= 12 and 1 <= p2 <= 12 and p1 != p2:
            return None, True, f"Ambiguous date '{clean}': cannot deterministically resolve day vs month"
        elif p1 > 12 and 1 <= p2 <= 12:
            if yr < 100:
                yr += 2000
            try:
                dt = datetime(yr, p2, p1)
                return dt.strftime("%Y-%m-%d"), False, None
            except ValueError:
                return None, False, f"Invalid date: {clean}"
        elif p2 > 12 and 1 <= p1 <= 12:
            if yr < 100:
                yr += 2000
            try:
                dt = datetime(yr, p1, p2)
                return dt.strftime("%Y-%m-%d"), False, None
            except ValueError:
                return None, False, f"Invalid date: {clean}"
        elif p1 == p2 and 1 <= p1 <= 12:
            if yr < 100:
                yr += 2000
            try:
                dt = datetime(yr, p1, p2)
                return dt.strftime("%Y-%m-%d"), False, None
            except ValueError:
                return None, False, f"Invalid date: {clean}"

    return None, True, f"Unrecognized or ambiguous date format: {clean}"


def parse_and_validate_amount(raw_val: any) -> Tuple[Optional[Decimal], Optional[str]]:
    """
    Parses amount string/number into Decimal and currency ISO code (or None if not present).
    Never guesses a default currency.
    """
    if raw_val is None:
        return None, None

    currency: Optional[str] = None
    val_str = str(raw_val).strip()

    if "₹" in val_str or re.search(r"\b(?:INR|Rs\.?)\b", val_str, re.IGNORECASE):
        currency = "INR"
    elif "₱" in val_str or re.search(r"\bPHP\b", val_str, re.IGNORECASE) or re.match(r"^P\s*[\d.,]+$", val_str):
        currency = "PHP"
    elif "$" in val_str or re.search(r"\bUSD\b", val_str, re.IGNORECASE):
        currency = "USD"
    elif "€" in val_str or re.search(r"\bEUR\b", val_str, re.IGNORECASE):
        currency = "EUR"
    elif "£" in val_str or re.search(r"\bGBP\b", val_str, re.IGNORECASE):
        currency = "GBP"

    clean_amt = re.sub(r"[^\d.]", "", val_str)
    if not clean_amt:
        return None, currency

    # Handle OCR misreading thousands comma as a dot (e.g. '8.506.68' -> '8506.68')
    if clean_amt.count(".") > 1:
        parts = clean_amt.split(".")
        clean_amt = "".join(parts[:-1]) + "." + parts[-1]

    try:
        dec = Decimal(clean_amt)
        return dec, currency
    except InvalidOperation:
        return None, currency


def cross_check_dates(bill_date_iso: Optional[str], due_date_iso: Optional[str]) -> Tuple[bool, Optional[str]]:
    if not bill_date_iso or not due_date_iso:
        return True, None

    try:
        b_dt = datetime.strptime(bill_date_iso, "%Y-%m-%d")
        d_dt = datetime.strptime(due_date_iso, "%Y-%m-%d")
        if d_dt < b_dt:
            return False, f"Inconsistency: due_date ({due_date_iso}) is earlier than bill_date ({bill_date_iso})"
        return True, None
    except ValueError:
        return True, None


def mask_identifier(ident: str) -> str:
    if not ident:
        return ""
    clean = str(ident).strip()
    if len(clean) <= 4:
        return "XXXX"
    return "X" * (len(clean) - 4) + clean[-4:]
