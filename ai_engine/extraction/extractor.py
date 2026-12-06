import json
import logging
import re
from typing import Callable, Dict, List, Optional
from uuid import UUID

from ai_engine.config import config
from ai_engine.schemas.common import DocumentType, PageText
from ai_engine.schemas.extraction import (
    ExtractionResult,
    FieldValue,
    ActionItem,
    SourceReference,
)
from ai_engine.extraction.knowledgebase import get_field_aliases
from ai_engine.extraction.prompts import (
    EXTRACTION_SYSTEM_PROMPT,
    REPAIR_PROMPT_TEMPLATE,
    get_extraction_user_prompt,
)
from ai_engine.extraction.validators import (
    parse_and_validate_date,
    parse_and_validate_amount,
    cross_check_dates,
    mask_identifier,
)

logger = logging.getLogger(__name__)

# Matches unambiguous or slash dates
DATE_CANDIDATE_RE = r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}\s*[A-Za-z]{2,9}\s*\d{2,4}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})"
AMOUNT_CANDIDATE_RE = r"([₹₱$€£P]?\s*(?:Rs\.?|INR|PHP|USD|EUR|GBP)?\s*[\d,]+(?:[.,]\d{3})*(?:\.\d{1,2})?(?:\s*(?:INR|PHP|USD|EUR|GBP|Rs\.?))?)"
ACCOUNT_CANDIDATE_RE = r"(?=[A-Za-z0-9\-]*\d)([A-Za-z0-9\-]{5,})"


def _alias_to_pattern(alias: str) -> str:
    """Converts a knowledgebase alias into a whitespace-tolerant regex."""
    parts = [re.escape(p) for p in alias.split()]
    return r"\b" + r"\s*".join(parts) + r"\b"


def _find_page_for_span(pages: List[PageText], span: str) -> int:
    for p in pages:
        if span in p.text:
            return p.page
    return 1


def extract_knowledgebase_fields(doc_type: DocumentType, pages: List[PageText]) -> Dict[str, FieldValue]:
    """
    Flexible, knowledgebase-driven field extractor.
    - Reads all aliases from ai_engine/knowledgebase.md.
    - Supports both same-line ('Due Date: 21 Apr 2025') and multi-column/next-line layouts
      ('Due Date\\n21 Apr 2025').
    - Never forces rigid required-field failures when a document omits optional concepts.
    """
    fields: Dict[str, FieldValue] = {}
    kb_fields = get_field_aliases()
    full_text = "\n".join(p.text for p in pages)
    lines = full_text.splitlines()

    # 1. Date fields from knowledgebase
    date_field_names = ["due_date", "bill_date", "appointment_date", "response_deadline", "transaction_date"]
    for fname in date_field_names:
        # On bills that already have bill_date, skip generic 'date' -> transaction_date collision
        if fname == "transaction_date" and doc_type in (DocumentType.ELECTRICITY_BILL, DocumentType.PHONE_BILL):
            continue

        aliases = kb_fields.get(fname, [])
        if not aliases:
            continue

        # Sort longest aliases first so 'due date' matches before 'date'
        sorted_aliases = sorted(aliases, key=len, reverse=True)
        alias_group = "|".join(_alias_to_pattern(a) for a in sorted_aliases)

        # Try same-line match first
        pat_same = rf"(?:{alias_group})\s*[:\-]?\s*{DATE_CANDIDATE_RE}"
        m = re.search(pat_same, full_text, re.IGNORECASE)
        raw_val = None
        raw_span = None

        if m:
            raw_val = m.group(1).strip()
            raw_span = m.group(0).strip()
        else:
            # Try multi-column / next-line match: label on line i, date on line i+1 or i+2
            for idx, line in enumerate(lines[:-1]):
                lm = re.search(rf"(?:{alias_group})", line, re.IGNORECASE)
                if lm:
                    rel_pos = lm.start() / max(1, len(line))
                    for offset in (1, 2):
                        if idx + offset >= len(lines):
                            break
                        cand_line = lines[idx + offset]
                        dates_on_next = re.findall(DATE_CANDIDATE_RE, cand_line)
                        if dates_on_next:
                            raw_val = dates_on_next[-1] if rel_pos > 0.5 else dates_on_next[0]
                            raw_span = f"{lm.group(0).strip()} -> {raw_val}"
                            break
                    if raw_val:
                        break

        if raw_val:
            iso_date, is_ambig, _ = parse_and_validate_date(raw_val)
            page_num = _find_page_for_span(pages, raw_val)
            if iso_date and not is_ambig:
                fields[fname] = FieldValue(
                    value=iso_date,
                    confidence=0.95,
                    page=page_num,
                    raw_text=raw_span,
                )
            elif is_ambig:
                fields[fname] = FieldValue(
                    value=None,
                    confidence=0.40,
                    page=page_num,
                    raw_text=raw_span,
                )

    # 2. Amount & Currency from knowledgebase (preserve priority order from knowledgebase.md)
    amt_aliases = kb_fields.get("amount", [])
    if amt_aliases:
        raw_amt = None
        raw_span = None

        # Pass 1: Same-line match across all aliases in priority order
        for alias in amt_aliases:
            pat_same = rf"{_alias_to_pattern(alias)}\s*[:\-]?\s*{AMOUNT_CANDIDATE_RE}"
            m = re.search(pat_same, full_text, re.IGNORECASE)
            if m and re.search(r"\d", m.group(1)):
                raw_amt = m.group(1).strip()
                raw_span = m.group(0).strip()
                break

        # Pass 2: Next-line fallback only if no same-line match was found
        if not raw_amt:
            for alias in amt_aliases:
                for idx, line in enumerate(lines[:-1]):
                    if re.search(_alias_to_pattern(alias), line, re.IGNORECASE):
                        nm = re.search(AMOUNT_CANDIDATE_RE, lines[idx + 1])
                        if nm and re.search(r"\d", nm.group(1)):
                            raw_amt = nm.group(1).strip()
                            raw_span = f"{alias} -> {raw_amt}"
                            break
                if raw_amt:
                    break

        if raw_amt:
            dec_amt, curr = parse_and_validate_amount(raw_amt)
            if dec_amt is not None:
                page_num = _find_page_for_span(pages, raw_amt)
                fields["amount"] = FieldValue(
                    value=dec_amt,
                    currency=curr,
                    confidence=0.96,
                    page=page_num,
                    raw_text=raw_span,
                )
                if curr is not None:
                    fields["currency"] = FieldValue(
                        value=curr,
                        confidence=0.95,
                        page=page_num,
                        raw_text=curr,
                    )

    # 3. Account / Reference IDs from knowledgebase (exclude date-like tokens)
    acc_aliases = sorted(kb_fields.get("account_reference_masked", []), key=len, reverse=True)
    if acc_aliases:
        alias_group = "|".join(_alias_to_pattern(a) for a in acc_aliases)
        pat_same = rf"(?:{alias_group})(?:\s*\([A-Z]+\))?\s*[:\-]?\s*{ACCOUNT_CANDIDATE_RE}"
        raw_acc = None
        for m in re.finditer(pat_same, full_text, re.IGNORECASE):
            cand = m.group(1).strip()
            if not re.match(r"^\d{1,2}[A-Za-z]{2,9}\d{2,4}$", cand):
                raw_acc = cand
                break
        if not raw_acc:
            for idx, line in enumerate(lines[:-1]):
                if re.search(rf"(?:{alias_group})", line, re.IGNORECASE):
                    for nm in re.finditer(ACCOUNT_CANDIDATE_RE, lines[idx + 1]):
                        cand = nm.group(1).strip()
                        if not re.match(r"^\d{1,2}[A-Za-z]{2,9}\d{2,4}$", cand):
                            raw_acc = cand
                            break
                    if raw_acc:
                        break

        if raw_acc:
            page_num = _find_page_for_span(pages, raw_acc)
            masked = mask_identifier(raw_acc)
            target_key = "reference" if doc_type == DocumentType.RECEIPT else "account_reference_masked"
            fields[target_key] = FieldValue(
                value=masked,
                confidence=0.94,
                page=page_num,
                raw_text=masked,
            )

    # 4. Issuer / Provider / Merchant from knowledgebase
    issuer_aliases = kb_fields.get("issuer", [])
    issuer_key = "merchant" if doc_type == DocumentType.RECEIPT else ("provider" if doc_type == DocumentType.APPOINTMENT_NOTICE else "issuer")
    # Check explicit known organization names in knowledgebase
    generic_labels = {"issued by", "billed by", "provider", "organization", "company", "merchant", "clinic", "hospital", "department"}
    for alias in issuer_aliases:
        if alias.lower() in generic_labels:
            continue
        if re.search(_alias_to_pattern(alias), full_text, re.IGNORECASE):
            fields[issuer_key] = FieldValue(
                value=alias.upper() if len(alias) <= 7 else alias.title(),
                confidence=0.95,
                page=_find_page_for_span(pages, alias),
                raw_text=alias,
            )
            break

    # 5. Payment Status (Hard Rule #8: Absent mark != "unpaid")
    if re.search(r"\b(?:unpaid|not\s+paid|overdue|past\s+due)\b", full_text, re.IGNORECASE):
        fields["payment_status"] = FieldValue(
            value="unpaid",
            confidence=0.92,
            page=1,
            raw_text="unpaid",
        )
    elif re.search(r"\b(?:paid\s+in\s+full|payment\s+received|settled|status\s*[:\-]?\s*paid)\b", full_text, re.IGNORECASE):
        fields["payment_status"] = FieldValue(
            value="paid",
            confidence=0.92,
            page=1,
            raw_text="paid",
        )

    return fields


def extract_document_data(
    document_id: UUID,
    doc_type: DocumentType,
    pages: List[PageText],
    llm_callable: Optional[Callable[[str], str]] = None,
) -> ExtractionResult:
    warnings: List[str] = []
    needs_review = False
    source_refs: List[SourceReference] = []
    action_items: List[ActionItem] = []

    if doc_type == DocumentType.UNKNOWN:
        summary = pages[0].text[:120].strip() if pages else "Unknown document"
        return ExtractionResult(
            document_id=document_id,
            document_type=DocumentType.UNKNOWN,
            fields={},
            action_items=[],
            overall_confidence=0.0,
            needs_review=True,
            warnings=["Document type could not be determined with sufficient confidence."],
            source_references=[],
            short_summary=summary,
        )

    # 1. Knowledgebase-driven flexible extraction
    fields = extract_knowledgebase_fields(doc_type, pages)

    # 2. If LLM is provided and key info (e.g. issuer, due_date, or amount) is missing, ask LLM
    core_missing = any(k not in fields for k in ("amount", "due_date", "issuer"))
    if llm_callable and (core_missing or len(fields) < 2):
        combined_text = "\n".join(f"[Page {p.page}]\n{p.text}" for p in pages)[:1600]
        user_prompt = get_extraction_user_prompt(doc_type, combined_text)
        full_prompt = f"{EXTRACTION_SYSTEM_PROMPT}\n\n{user_prompt}"

        raw_resp = ""
        try:
            raw_resp = llm_callable(full_prompt)
            data = _parse_llm_json(raw_resp)
        except Exception as e:
            logger.warning(f"Initial LLM response failed to parse as JSON: {e}. Retrying once...")
            try:
                repair_prompt = REPAIR_PROMPT_TEMPLATE.format(error=str(e), previous_output=raw_resp[:500])
                repaired_resp = llm_callable(repair_prompt)
                data = _parse_llm_json(repaired_resp)
            except Exception as e2:
                logger.error(f"LLM JSON repair failed: {e2}.")
                data = None
                warnings.append("LLM extraction output was malformed JSON.")
                needs_review = True

        if data and isinstance(data, dict):
            llm_fields = data.get("fields", {})
            for fname, finfo in llm_fields.items():
                if fname not in fields or fields[fname].value is None:
                    if isinstance(finfo, dict):
                        val = finfo.get("value")
                        if val is None:
                            continue
                        curr = finfo.get("currency")
                        conf = float(finfo.get("confidence", 0.5))
                        page_num = int(finfo.get("page", 1))
                        raw_t = finfo.get("raw_text", str(val))

                        if "date" in fname and val:
                            iso_d, ambig, warn = parse_and_validate_date(str(val))
                            if ambig:
                                val = None
                                conf = 0.4
                                warnings.append(f"Field '{fname}': {warn}")
                                needs_review = True
                            else:
                                val = iso_d

                        if "amount" in fname and val:
                            dec_amt, c = parse_and_validate_amount(val)
                            val = dec_amt
                            if c:
                                curr = c

                        fields[fname] = FieldValue(
                            value=val,
                            currency=curr,
                            confidence=conf,
                            page=page_num,
                            raw_text=raw_t,
                        )

            for item in data.get("action_items", []):
                if isinstance(item, dict):
                    action_items.append(
                        ActionItem(
                            type=item.get("type", "general"),
                            date=item.get("date"),
                            description=item.get("description", ""),
                            page=int(item.get("page", 1)),
                        )
                    )

    # 3. Populate action items from extracted dates
    if not action_items:
        if "due_date" in fields and fields["due_date"].value:
            action_items.append(
                ActionItem(
                    type="payment_deadline",
                    date=str(fields["due_date"].value),
                    description="Pay bill by due date",
                    page=fields["due_date"].page,
                )
            )
        elif "response_deadline" in fields and fields["response_deadline"].value:
            action_items.append(
                ActionItem(
                    type="response_deadline",
                    date=str(fields["response_deadline"].value),
                    description="Respond to notice by deadline",
                    page=fields["response_deadline"].page,
                )
            )
        elif "appointment_date" in fields and fields["appointment_date"].value:
            action_items.append(
                ActionItem(
                    type="appointment",
                    date=str(fields["appointment_date"].value),
                    description="Scheduled appointment",
                    page=fields["appointment_date"].page,
                )
            )

    # 4. Cross check dates
    bill_d = str(fields["bill_date"].value) if "bill_date" in fields and fields["bill_date"].value else None
    due_d = str(fields["due_date"].value) if "due_date" in fields and fields["due_date"].value else None
    valid_dates, date_err = cross_check_dates(bill_d, due_d)
    if not valid_dates and date_err:
        warnings.append(date_err)
        needs_review = True

    # 5. Populate source references & review flags (no rigid required-field spam)
    confidences = []
    for fname, fval in fields.items():
        confidences.append(fval.confidence)
        if fval.confidence < config.CONFIDENCE_THRESHOLD_REVIEW:
            needs_review = True
            warnings.append(f"Confidence for field '{fname}' ({fval.confidence:.2f}) is below threshold ({config.CONFIDENCE_THRESHOLD_REVIEW}).")

        if fval.raw_text:
            source_refs.append(
                SourceReference(
                    page=fval.page,
                    text_span=fval.raw_text,
                )
            )

    if not fields:
        needs_review = True
        warnings.append("No structured fields could be extracted from document.")

    overall_conf = sum(confidences) / len(confidences) if confidences else 0.0
    overall_conf = round(overall_conf, 2)

    return ExtractionResult(
        document_id=document_id,
        document_type=doc_type,
        fields=fields,
        action_items=action_items,
        overall_confidence=overall_conf,
        needs_review=needs_review,
        warnings=warnings,
        source_references=source_refs,
        extraction_schema_version=config.EXTRACTION_SCHEMA_VERSION,
        embedding_model=config.EMBEDDING_MODEL_NAME,
    )


def _parse_llm_json(raw: str) -> dict:
    clean = raw.strip()
    if clean.startswith("```json"):
        clean = clean[7:]
    if clean.startswith("```"):
        clean = clean[3:]
    if clean.endswith("```"):
        clean = clean[:-3]
    return json.loads(clean.strip())
