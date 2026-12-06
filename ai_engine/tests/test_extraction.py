import uuid
from decimal import Decimal
import pytest
from ai_engine.schemas.common import DocumentType, PageText
from ai_engine.classification.heuristics import classify_by_heuristics
from ai_engine.extraction.extractor import extract_document_data
from ai_engine.extraction.validators import (
    parse_and_validate_date,
    cross_check_dates,
    mask_identifier,
)


def test_classify_electricity_bill():
    pages = [
        PageText(
            page=1,
            text="Maharashtra Power Distribution Electricity Bill\nUnits Consumed: 240 kWh\nConsumer No: 987654321",
            method="pymupdf",
        )
    ]
    doc_type, conf = classify_by_heuristics(pages)
    assert doc_type == DocumentType.ELECTRICITY_BILL
    assert conf >= 0.70


def test_classify_receipt():
    pages = [
        PageText(
            page=1,
            text="Starbucks Coffee\nTax Invoice / Receipt\nCashier: Bob\nSubtotal: 450.00\nGrand Total: Rs 472.50\nThank you for visiting!",
            method="pymupdf",
        )
    ]
    doc_type, conf = classify_by_heuristics(pages)
    assert doc_type == DocumentType.RECEIPT
    assert conf >= 0.70


def test_ambiguous_date_validation():
    # 05/06/2026 is ambiguous (could be 5th June or 6th May)
    date_iso, is_ambig, warn = parse_and_validate_date("05/06/2026")
    assert is_ambig is True
    assert date_iso is None

    # Unambiguous date formats
    date_iso, is_ambig, _ = parse_and_validate_date("05 Dec 2026")
    assert is_ambig is False
    assert date_iso == "2026-12-05"

    date_iso, is_ambig, _ = parse_and_validate_date("2026-11-27")
    assert is_ambig is False
    assert date_iso == "2026-11-27"


def test_cross_check_dates():
    # Due date before bill date should fail
    ok, err = cross_check_dates(bill_date_iso="2026-12-10", due_date_iso="2026-12-05")
    assert ok is False
    assert "Inconsistency" in err

    # Valid sequence
    ok, err = cross_check_dates(bill_date_iso="2026-12-01", due_date_iso="2026-12-15")
    assert ok is True
    assert err is None


def test_mask_identifier():
    assert mask_identifier("123456789") == "XXXXX6789"
    assert mask_identifier("1234") == "XXXX"


def test_extraction_pipeline():
    doc_id = uuid.uuid4()
    pages = [
        PageText(
            page=1,
            text="Tata Power Electricity Bill\nConsumer No: 9876543210\nBill Date: 01 Dec 2026\nDue Date: 15 Dec 2026\nTotal Amount Due: Rs 1450.00",
            method="pymupdf",
        )
    ]
    result = extract_document_data(
        document_id=doc_id,
        doc_type=DocumentType.ELECTRICITY_BILL,
        pages=pages,
    )

    assert result.document_id == doc_id
    assert result.document_type == DocumentType.ELECTRICITY_BILL
    assert "amount" in result.fields
    assert result.fields["amount"].value == Decimal("1450.00")
    assert result.fields["due_date"].value == "2026-12-15"
    assert len(result.action_items) >= 1
    assert result.action_items[0].date == "2026-12-15"
    assert len(result.source_references) >= 1
