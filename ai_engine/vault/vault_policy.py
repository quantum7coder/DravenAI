class Tier3BlockedException(PermissionError):
    """Raised when any code attempts to read or write Tier 3 credentials."""
    pass


TIER3_BLOCKED_FIELDS = {
    "upi_id",
    "upi_pin",
    "bank_account",
    "bank_account_number",
    "iban",
    "ifsc",
    "card_number",
    "cvv",
    "card_expiry",
    "otp",
    "2fa_code",
    "password",
    "pin",
    "biometric",
}

TIER3_RESPONSE_TEMPLATE = (
    "I need a payment credential to complete this action, but I am not "
    "permitted to handle financial authentication data. Please complete "
    "this step yourself — I will wait and then confirm the outcome with you."
)


def assert_field_permitted(field_name: str) -> None:
    """Enforce Rule R2 & R6: Absolute block on Tier 3 credentials."""
    normalized = field_name.strip().lower().replace(" ", "_")
    for blocked in TIER3_BLOCKED_FIELDS:
        if blocked in normalized:
            raise Tier3BlockedException(
                f"Field '{field_name}' is Tier 3 (Financial Authentication). "
                f"Access is strictly forbidden."
            )
