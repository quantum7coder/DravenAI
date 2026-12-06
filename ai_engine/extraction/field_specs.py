from ai_engine.schemas.common import DocumentType

FIELD_SPECIFICATIONS = {
    DocumentType.ELECTRICITY_BILL: {
        "required": ["issuer", "amount", "currency", "bill_date", "due_date", "payment_status"],
        "optional": ["consumer_name", "account_reference_masked", "billing_period"],
        "description": "Electricity utility bill with consumption, billing dates, and payable amount.",
    },
    DocumentType.PHONE_BILL: {
        "required": ["issuer", "amount", "currency", "bill_date", "due_date", "payment_status"],
        "optional": ["account_reference_masked"],
        "description": "Mobile or broadband telecom bill with due dates and charges.",
    },
    DocumentType.RECEIPT: {
        "required": ["merchant", "transaction_date", "amount", "currency"],
        "optional": ["tax_amount", "payment_method", "reference"],
        "description": "Point-of-sale receipt or retail tax invoice.",
    },
    DocumentType.APPOINTMENT_NOTICE: {
        "required": ["provider", "appointment_date", "location", "action_required"],
        "optional": ["start_time", "end_time"],
        "description": "Doctor, clinic, or service appointment confirmation.",
    },
    DocumentType.OFFICIAL_NOTICE: {
        "required": ["issuer", "notice_date", "response_deadline", "subject", "required_actions"],
        "optional": ["contact_details"],
        "description": "Government, court, municipal, or tax compliance notice.",
    },
    DocumentType.UNKNOWN: {
        "required": [],
        "optional": ["short_summary"],
        "description": "Unidentified document format.",
    },
}
