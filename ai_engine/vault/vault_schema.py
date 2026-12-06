from pydantic import BaseModel, Field
from typing import Optional


class Tier1Profile(BaseModel):
    """TIER 1 — Agent Autonomous: Agent reads and uses these without asking the user."""
    full_name: Optional[str] = None
    preferred_name: Optional[str] = None
    phone_number: Optional[str] = None
    email_address: Optional[str] = None
    home_address: Optional[str] = None
    city: Optional[str] = None
    postcode: Optional[str] = None
    country: Optional[str] = None
    date_of_birth: Optional[str] = None
    nationality: Optional[str] = None
    employer: Optional[str] = None
    emergency_contact_name: Optional[str] = None
    emergency_contact_phone: Optional[str] = None


class Tier2Credentials(BaseModel):
    """TIER 2 — Agent Presents, User Confirms: Agent drafts; user reviews before sending."""
    national_id_number: Optional[str] = None
    passport_number: Optional[str] = None
    driver_license_number: Optional[str] = None
    health_insurance_member_id: Optional[str] = None
    student_or_employee_id: Optional[str] = None


class GmailTokens(BaseModel):
    """Encrypted OAuth tokens for Gmail. Stored in vault so they survive server restarts."""
    gmail_address: Optional[str] = None      # e.g. user@gmail.com
    refresh_token: Optional[str] = None      # long-lived; never overwritten with null/empty
    access_token: Optional[str] = None       # short-lived; refreshed automatically
    token_uri: str = "https://oauth2.googleapis.com/token"
    expires_at: Optional[str] = None         # ISO UTC expiration timestamp
    scopes: list[str] = Field(default_factory=lambda: ["https://www.googleapis.com/auth/gmail.readonly"])
    connected_at: Optional[str] = None       # ISO timestamp of when the user authorized
    reauth_required: bool = False            # True when refresh token is revoked/expired


class PersonalVault(BaseModel):
    tier1: Tier1Profile = Field(default_factory=Tier1Profile)
    tier2: Tier2Credentials = Field(default_factory=Tier2Credentials)
    gmail: GmailTokens = Field(default_factory=GmailTokens)
