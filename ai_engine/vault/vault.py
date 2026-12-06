import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from cryptography.fernet import Fernet
import base64
import hashlib

from ai_engine.vault.vault_schema import PersonalVault, Tier1Profile, Tier2Credentials, GmailTokens
from ai_engine.vault.vault_policy import assert_field_permitted, TIER3_RESPONSE_TEMPLATE

logger = logging.getLogger(__name__)


class CredentialVault:
    """Encrypted local storage for personal profile data.
    Decrypted strictly in memory, never written in plaintext.
    """

    def __init__(self, vault_path: Optional[Path] = None, passphrase: str = "lifedesk-default-key"):
        canonical_backend_vault = Path(__file__).resolve().parents[3] / "backend" / "ai_engine" / "vault" / "vault.enc"
        if vault_path is not None:
            self.vault_path = vault_path
        elif canonical_backend_vault.parent.exists():
            self.vault_path = canonical_backend_vault
        else:
            self.vault_path = Path(__file__).parent / "vault.enc"
        # Derive 32-byte key for Fernet
        key = base64.urlsafe_b64encode(hashlib.sha256(passphrase.encode()).digest())
        self._fernet = Fernet(key)
        self._vault_data: PersonalVault = PersonalVault()
        self._load()

    def _load(self):
        if self.vault_path.exists():
            try:
                encrypted_bytes = self.vault_path.read_bytes()
                decrypted = self._fernet.decrypt(encrypted_bytes).decode("utf-8")
                data_dict = json.loads(decrypted)
                self._vault_data = PersonalVault.model_validate(data_dict)
            except Exception as e:
                logger.warning(f"Could not decrypt vault at {self.vault_path}: {e}")
                self._vault_data = PersonalVault()

    def save(self):
        serialized = self._vault_data.model_dump_json()
        encrypted = self._fernet.encrypt(serialized.encode("utf-8"))
        self.vault_path.write_bytes(encrypted)

    def get_tier1(self) -> Tier1Profile:
        return self._vault_data.tier1

    def get_tier2(self) -> Tier2Credentials:
        return self._vault_data.tier2

    def update_tier1(self, **kwargs) -> Tier1Profile:
        for k, v in kwargs.items():
            assert_field_permitted(k)
            if hasattr(self._vault_data.tier1, k):
                setattr(self._vault_data.tier1, k, v)
        self.save()
        return self._vault_data.tier1

    def update_tier2(self, **kwargs) -> Tier2Credentials:
        for k, v in kwargs.items():
            assert_field_permitted(k)
            if hasattr(self._vault_data.tier2, k):
                setattr(self._vault_data.tier2, k, v)
        self.save()
        return self._vault_data.tier2

    def summary_for_prompt(self) -> str:
        t1 = self._vault_data.tier1
        parts = []
        if t1.full_name:
            parts.append(f"User Name: {t1.full_name}")
        if t1.city:
            parts.append(f"City: {t1.city}")
        if t1.phone_number:
            parts.append(f"Phone: {t1.phone_number}")
        return ", ".join(parts) if parts else "User Profile: Not configured yet"

    # ------------------------------------------------------------------ #
    # Gmail token persistence                                            #
    # ------------------------------------------------------------------ #

    def save_gmail_tokens(
        self,
        refresh_token: Optional[str],
        access_token: str,
        gmail_address: str = "",
        expires_in: Optional[int] = None,
        scopes: Optional[list[str]] = None,
    ) -> None:
        """Persist Gmail OAuth tokens encrypted to disk.
        Never overwrites a valid existing refresh_token with None or empty string.
        """
        existing_rt = self._vault_data.gmail.refresh_token
        effective_rt = refresh_token if (refresh_token and refresh_token.strip()) else existing_rt

        self._vault_data.gmail.refresh_token = effective_rt
        self._vault_data.gmail.access_token = access_token
        if gmail_address:
            self._vault_data.gmail.gmail_address = gmail_address
        if expires_in:
            exp = datetime.now(timezone.utc) + timedelta(seconds=max(int(expires_in) - 60, 60))
            self._vault_data.gmail.expires_at = exp.isoformat()
        if scopes:
            self._vault_data.gmail.scopes = scopes
        self._vault_data.gmail.connected_at = datetime.now(timezone.utc).isoformat()
        self._vault_data.gmail.reauth_required = False
        self.save()
        logger.info(
            "Gmail tokens saved (account=%s, has_refresh_token=%s)",
            self._vault_data.gmail.gmail_address or "unknown",
            bool(effective_rt),
        )

    def mark_gmail_reauth_required(self, reason: str = "") -> None:
        """Mark Gmail connection as needing reauthorization (prevents infinite refresh loops)."""
        self._vault_data.gmail.reauth_required = True
        self.save()
        logger.warning("Gmail marked reauth_required: %s", reason)

    def get_gmail_tokens(self) -> GmailTokens:
        """Return stored Gmail tokens."""
        return self._vault_data.gmail

    def clear_gmail_tokens(self) -> None:
        """Remove Gmail tokens upon user disconnect."""
        self._vault_data.gmail = GmailTokens()
        self.save()


vault = CredentialVault()
