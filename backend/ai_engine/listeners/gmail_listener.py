import base64
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ai_engine.listeners.email_schema import EmailMessage
from ai_engine.listeners.inbox_store import classify_email, inbox_store
from ai_engine.vault.vault import vault

logger = logging.getLogger(__name__)

_MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB guardrail per attachment
_ATTACHMENTS_DIR = Path(__file__).resolve().parents[3] / "backend" / "storage" / "documents"

_PHISHING_PATTERNS = [
    (re.compile(r"\b(verify\s+your\s+(account|password|pin)|enter\s+your\s+(otp|upi\s*pin|cvv|password)|account\s+(suspended|locked|compromised)|urgent\s+wire\s+transfer|claim\s+your\s+(prize|lottery)|reset\s+your\s+bank)\b", re.IGNORECASE), "credential/phishing language"),
    (re.compile(r"https?://(?:bit\.ly|tinyurl\.com|t\.co|rb\.gy)/", re.IGNORECASE), "suspicious shortened URL"),
    (re.compile(r"\b(malware|ransomware|trojan|keylogger)\b", re.IGNORECASE), "malicious software reference"),
]
_DANGEROUS_EXT_RE = re.compile(r"\.(exe|bat|cmd|scr|js|vbs|ps1|msi|apk|html?)\b", re.IGNORECASE)


def check_email_legitimacy(sender: str, subject: str, body: str, attachment_names: Optional[List[str]] = None) -> Tuple[bool, str]:
    """Check whether an email looks legitimate before downloading any attachment.
    Returns (is_legit, reason).
    """
    combined = f"{subject}\n{body}"
    for pat, label in _PHISHING_PATTERNS:
        if pat.search(combined):
            return False, f"Detected {label}"

    for name in attachment_names or []:
        if _DANGEROUS_EXT_RE.search(name):
            return False, f"Suspicious executable/script extension in attachment '{name}'"

    # Check obvious brand-spoofing (e.g. claims to be PayPal/Google/Bank from unrelated free domain)
    sender_lower = sender.lower()
    if any(brand in sender_lower.split("<")[0] for brand in ["paypal", "apple support", "microsoft security", "bank of"]):
        if any(free_dom in sender_lower for free_dom in ["@gmail.com", "@yahoo.com", "@hotmail.com"]):
            return False, "Sender display name spoofs an institution using a free webmail address"

    return True, "ok"


def _strip_html(raw_html: str) -> str:
    """Fallback HTML-to-text cleanup when a Gmail message has only text/html."""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_body_from_payload(payload: Dict[str, Any], fallback_snippet: str = "") -> str:
    """Recursively extract plain-text body from Gmail message payload."""
    mime_type = payload.get("mimeType", "")
    body_data = payload.get("body", {}).get("data", "")

    if mime_type == "text/plain" and body_data:
        return base64.urlsafe_b64decode(body_data + "==").decode("utf-8", errors="ignore").strip()

    for part in payload.get("parts", []) or []:
        part_mime = part.get("mimeType", "")
        if part_mime == "text/plain":
            data_b64 = part.get("body", {}).get("data", "")
            if data_b64:
                return base64.urlsafe_b64decode(data_b64 + "==").decode("utf-8", errors="ignore").strip()
        elif part_mime.startswith("multipart/"):
            nested = _extract_body_from_payload(part, "")
            if nested:
                return nested

    # Fallback to text/html if no text/plain part existed
    if mime_type == "text/html" and body_data:
        html = base64.urlsafe_b64decode(body_data + "==").decode("utf-8", errors="ignore")
        return _strip_html(html)
    for part in payload.get("parts", []) or []:
        if part.get("mimeType") == "text/html":
            data_b64 = part.get("body", {}).get("data", "")
            if data_b64:
                html = base64.urlsafe_b64decode(data_b64 + "==").decode("utf-8", errors="ignore")
                return _strip_html(html)

    return fallback_snippet


def _find_pdf_attachments(payload: Dict[str, Any]) -> List[Dict[str, str]]:
    """Recursively locate PDF attachments (filename + attachmentId) in a Gmail payload."""
    found: List[Dict[str, str]] = []
    filename = (payload.get("filename") or "").strip()
    mime_type = (payload.get("mimeType") or "").lower()
    att_id = (payload.get("body") or {}).get("attachmentId")

    if att_id and (filename.lower().endswith(".pdf") or mime_type == "application/pdf"):
        found.append({"filename": filename or "attachment.pdf", "attachment_id": att_id})

    for part in payload.get("parts", []) or []:
        found.extend(_find_pdf_attachments(part))
    return found


_RAPID_OCR = None


def _get_rapid_ocr():
    global _RAPID_OCR
    if _RAPID_OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _RAPID_OCR = RapidOCR()
    return _RAPID_OCR


def _extract_pdf_bytes_with_ocr(pdf_bytes: bytes, filename: str = "attachment.pdf") -> Tuple[str, List[str]]:
    """Extract text per page from PDF bytes in-memory using PyMuPDF + 200 DPI RapidOCR."""
    text_parts: List[str] = []
    pages_list: List[str] = []
    try:
        import pymupdf
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        for page_idx, page in enumerate(doc):
            if page_idx >= 10:
                break
            page_text = (page.get_text() or "").replace("\x00", "").strip()
            if not page_text:
                try:
                    ocr = _get_rapid_ocr()
                    pix = page.get_pixmap(dpi=200)
                    result, _ = ocr(pix.tobytes("png"))
                    if result:
                        page_text = " ".join(item[1] for item in result if len(item) >= 2 and item[1]).strip()
                except Exception as ocr_exc:
                    logger.warning("[GmailOCR] OCR failed on %s page %d: %s", filename, page_idx + 1, ocr_exc)
            if page_text:
                formatted = f"[Page {page_idx + 1}] {page_text}"
                text_parts.append(formatted)
                pages_list.append(formatted)
        doc.close()
    except Exception as exc:
        logger.warning("[GmailPDF] Failed to parse PDF %s: %s", filename, exc)

    combined = "\n".join(text_parts).strip()
    try:
        from ai_engine.agent.memory import sanitize_and_validate_fact
        combined, _ = sanitize_and_validate_fact(combined)
        pages_list = [sanitize_and_validate_fact(p)[0] for p in pages_list]
    except Exception:
        pass
    return combined, pages_list


class GmailLiveClient:
    """Handles Google OAuth 2.0 flow, token refresh, and live Gmail API interactions."""

    TOKEN_URL = "https://oauth2.googleapis.com/token"
    GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

    def get_auth_url(self, client_id: str, redirect_uri: str, force_consent: Optional[bool] = None) -> str:
        """Constructs the Google OAuth2 consent URL.
        Uses access_type='offline'. Only forces prompt='consent' when no refresh_token
        exists yet (or force_consent=True) to recover offline access without unnecessary prompts.
        """
        tokens = vault.get_gmail_tokens()
        need_consent = force_consent if force_consent is not None else (not tokens.refresh_token or tokens.reauth_required)

        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/userinfo.email",
            "access_type": "offline",
        }
        if need_consent:
            params["prompt"] = "consent"
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"

    def exchange_code_for_tokens(self, code: str, client_id: str, client_secret: str, redirect_uri: str) -> Dict[str, Any]:
        """Exchanges authorization code for access_token, expires_in, and refresh_token."""
        data = urllib.parse.urlencode({
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }).encode("utf-8")

        req = urllib.request.Request(
            self.TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def refresh_access_token(self, refresh_token: str, client_id: str, client_secret: str) -> str:
        """Backward-compatible wrapper returning access_token string or ''."""
        token, _, _ = self.refresh_access_token_detailed(refresh_token, client_id, client_secret)
        return token or ""

    def refresh_access_token_detailed(
        self,
        refresh_token: str,
        client_id: str,
        client_secret: str,
    ) -> Tuple[Optional[str], Optional[str], str]:
        """Refresh access_token with full error classification.
        Returns (new_access_token, error_code, error_message).
        """
        if not refresh_token:
            return None, "missing_refresh_token", "No Gmail refresh token stored. Please connect Gmail via OAuth."
        if not client_id or not client_secret:
            return None, "invalid_client", "Google OAuth client_id or client_secret is missing from configuration."

        data = urllib.parse.urlencode({
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
        }).encode("utf-8")

        req = urllib.request.Request(
            self.TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp_data = json.loads(resp.read().decode("utf-8"))
                access_token = resp_data.get("access_token")
                expires_in = resp_data.get("expires_in", 3600)
                if not access_token:
                    return None, "refresh_failed", "Token endpoint returned no access_token."
                vault.save_gmail_tokens(
                    refresh_token=None,  # Preserve existing refresh_token!
                    access_token=access_token,
                    expires_in=expires_in,
                )
                return access_token, None, "ok"
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            err_lower = body.lower()
            if "invalid_grant" in err_lower or "token has been expired or revoked" in err_lower:
                vault.mark_gmail_reauth_required("invalid_grant / expired or revoked refresh token")
                return (
                    None,
                    "reauth_required",
                    "Gmail authorization has expired or been revoked (Google Testing-mode refresh tokens expire after 7 days). Please reconnect Gmail.",
                )
            if "invalid_client" in err_lower:
                return None, "invalid_client", "Google OAuth client credentials are invalid."
            return None, "refresh_http_error", f"OAuth token refresh failed (HTTP {e.code})."
        except Exception as exc:
            return None, "network_error", f"Network error during OAuth token refresh: {exc}"

    def _is_token_expired(self, expires_at_iso: Optional[str]) -> bool:
        if not expires_at_iso:
            return True
        try:
            exp = datetime.fromisoformat(expires_at_iso)
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            return datetime.now(timezone.utc) >= exp
        except Exception:
            return True

    def get_valid_access_token(
        self,
        client_id: str,
        client_secret: str,
        request_id: str = "n/a",
        user_id: str = "n/a",
    ) -> Tuple[Optional[str], Optional[str], str]:
        """Load stored credentials from vault, check expiration, refresh once if needed,
        and log secure diagnostics (never logging raw tokens or secrets).
        """
        tokens = vault.get_gmail_tokens()
        has_access = bool(tokens.access_token)
        has_refresh = bool(tokens.refresh_token)
        expired = self._is_token_expired(tokens.expires_at)

        logger.info(
            "[GmailAuth] req_id=%s user_id=%s account=%s has_access=%s has_refresh=%s expired=%s reauth_required=%s",
            request_id,
            user_id,
            tokens.gmail_address or "unknown",
            has_access,
            has_refresh,
            expired,
            tokens.reauth_required,
        )

        if tokens.reauth_required:
            return None, "reauth_required", "Gmail connection requires reauthorization. Please reconnect Gmail."

        if not has_refresh and not has_access:
            return None, "not_connected", "Gmail is not connected. Please authorize Gmail access first."

        if has_access and not expired:
            return tokens.access_token, None, "ok"

        # Refresh once using stored refresh_token
        new_token, err_code, err_msg = self.refresh_access_token_detailed(
            refresh_token=tokens.refresh_token or "",
            client_id=client_id,
            client_secret=client_secret,
        )
        logger.info(
            "[GmailRefresh] req_id=%s user_id=%s refresh_ok=%s error_code=%s",
            request_id,
            user_id,
            bool(new_token),
            err_code,
        )
        return new_token, err_code, err_msg

    def fetch_user_profile_email(self, access_token: str) -> str:
        """Fetch the authenticated user's own Gmail address from users/me/profile."""
        url = f"{self.GMAIL_API_BASE}/profile"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                email_addr = data.get("emailAddress", "")
                if email_addr:
                    tokens = vault.get_gmail_tokens()
                    if tokens.gmail_address != email_addr:
                        vault.save_gmail_tokens(
                            refresh_token=None,
                            access_token=access_token,
                            gmail_address=email_addr,
                        )
                return email_addr
        except Exception as exc:
            logger.warning("[GmailProfile] Failed to fetch user profile email: %s", exc)
            return ""

    def download_pdf_attachments(
        self,
        access_token: str,
        msg_id: str,
        payload: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Fetch and OCR-scan PDF attachments in memory (without saving to disk) with size & header guardrails."""
        pdf_specs = _find_pdf_attachments(payload)
        if not pdf_specs:
            return []

        results: List[Dict[str, Any]] = []

        for spec in pdf_specs[:3]:  # Cap at 3 PDFs per email
            raw_name = Path(spec["filename"]).name
            safe_name = re.sub(r"[^A-Za-z0-9._\-]", "_", raw_name)
            if not safe_name.lower().endswith(".pdf"):
                safe_name += ".pdf"

            att_url = f"{self.GMAIL_API_BASE}/messages/{msg_id}/attachments/{spec['attachment_id']}"
            req = urllib.request.Request(att_url, headers={"Authorization": f"Bearer {access_token}"})
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    att_json = json.loads(resp.read().decode("utf-8"))
                size = int(att_json.get("size") or 0)
                if size > _MAX_PDF_BYTES:
                    logger.warning("[GmailPDF] Skipped %s (size=%d exceeds 10MB guardrail)", safe_name, size)
                    continue
                data_b64 = att_json.get("data", "")
                if not data_b64:
                    continue
                pdf_bytes = base64.urlsafe_b64decode(data_b64 + "==")
                if len(pdf_bytes) > _MAX_PDF_BYTES or not pdf_bytes.startswith(b"%PDF"):
                    logger.warning("[GmailPDF] Rejected %s (invalid PDF header or oversized)", safe_name)
                    continue

                extracted, page_texts = _extract_pdf_bytes_with_ocr(pdf_bytes, filename=safe_name)
                results.append({
                    "filename": safe_name,
                    "extracted_text": extracted[:12000],
                    "pages": page_texts,
                })
                logger.info("[GmailPDF] In-memory OCR extracted %s (%d chars, %d pages)", safe_name, len(extracted), len(page_texts))
            except Exception as exc:
                logger.warning("[GmailPDF] Error fetching/scanning attachment %s: %s", safe_name, exc)

        return results

    def fetch_live_messages(
        self,
        access_token: str,
        max_results: int = 10,
        query: str = "in:inbox",
        include_attachments: bool = False,
    ) -> List[EmailMessage]:
        """Execute users.messages.list followed by users.messages.get (userId='me')."""
        q_param = urllib.parse.quote(query)
        url = f"{self.GMAIL_API_BASE}/messages?maxResults={max_results}&q={q_param}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})

        emails: List[EmailMessage] = []
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            messages = data.get("messages", [])

        for m in messages:
            msg_id = m.get("id")
            if not msg_id:
                continue
            msg_url = f"{self.GMAIL_API_BASE}/messages/{msg_id}?format=full"
            msg_req = urllib.request.Request(msg_url, headers={"Authorization": f"Bearer {access_token}"})

            with urllib.request.urlopen(msg_req, timeout=10) as msg_resp:
                detail = json.loads(msg_resp.read().decode("utf-8"))

                payload = detail.get("payload", {})
                headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
                subject = headers.get("subject", "(No Subject)")
                sender = headers.get("from", "Unknown Sender")
                date_str = headers.get("date", "")
                snippet = detail.get("snippet", "")
                body = _extract_body_from_payload(payload, fallback_snippet=snippet)
                if date_str:
                    body = f"[Date: {date_str}]\n{body}"

                pdf_specs = _find_pdf_attachments(payload)
                attachments: List[Dict[str, Any]] = []
                security_warning: Optional[str] = None

                if include_attachments and pdf_specs:
                    att_names = [p["filename"] for p in pdf_specs]
                    is_legit, reason = check_email_legitimacy(sender, subject, body, att_names)
                    if not is_legit:
                        security_warning = (
                            f"⚠️ Security Warning: Blocked attachment download from '{sender}' "
                            f"because this email looks suspicious ({reason})."
                        )
                        logger.warning("[GmailSecurity] Blocked attachment download msg_id=%s reason=%s", msg_id, reason)
                    else:
                        attachments = self.download_pdf_attachments(access_token, msg_id, payload)
                        for att in attachments:
                            if att.get("extracted_text"):
                                body += f"\n\n[PDF Attachment: {att['filename']}]\n{att['extracted_text']}"

                category = classify_email(sender, subject, body)
                email_obj = EmailMessage(
                    id=msg_id,
                    sender=sender,
                    subject=subject,
                    body=body,
                    snippet=snippet,
                    category=category,
                    has_attachments=bool(pdf_specs),
                    attachments=attachments,
                    security_warning=security_warning,
                )
                emails.append(email_obj)
                inbox_store.add_email(email_obj)

        return emails

    def execute_gmail_query(
        self,
        client_id: str,
        client_secret: str,
        gmail_query: str = "in:inbox",
        max_results: int = 5,
        operation: str = "search_emails",
        request_id: str = "n/a",
        user_id: str = "n/a",
        include_attachments: bool = False,
    ) -> Dict[str, Any]:
        """End-to-end authenticated Gmail retrieval with structured result & error classification."""
        access_token, err_code, err_msg = self.get_valid_access_token(
            client_id=client_id,
            client_secret=client_secret,
            request_id=request_id,
            user_id=user_id,
        )
        if not access_token:
            return {
                "status": "error",
                "operation": operation,
                "error_code": err_code,
                "message": err_msg,
                "message_count": 0,
                "emails": [],
            }

        try:
            emails = self.fetch_live_messages(
                access_token=access_token,
                max_results=max_results,
                query=gmail_query,
                include_attachments=include_attachments,
            )
            logger.info(
                "[GmailFetch] req_id=%s user_id=%s op=%s query=%r count=%d",
                request_id,
                user_id,
                operation,
                gmail_query,
                len(emails),
            )
            return {
                "status": "success",
                "operation": operation,
                "message_count": len(emails),
                "emails": emails,
            }
        except urllib.error.HTTPError as e:
            if e.code == 401:
                # Access token was rejected despite not being marked expired; refresh once and retry once
                tokens = vault.get_gmail_tokens()
                new_tok, r_code, r_msg = self.refresh_access_token_detailed(
                    tokens.refresh_token or "", client_id, client_secret
                )
                if new_tok:
                    try:
                        emails = self.fetch_live_messages(access_token=new_tok, max_results=max_results, query=gmail_query)
                        return {
                            "status": "success",
                            "operation": operation,
                            "message_count": len(emails),
                            "emails": emails,
                        }
                    except Exception as retry_exc:
                        return {
                            "status": "error",
                            "operation": operation,
                            "error_code": "gmail_api_error",
                            "message": f"Gmail API error after token refresh: {retry_exc}",
                            "message_count": 0,
                            "emails": [],
                        }
                return {
                    "status": "error",
                    "operation": operation,
                    "error_code": r_code or "unauthorized",
                    "message": r_msg,
                    "message_count": 0,
                    "emails": [],
                }
            if e.code == 403:
                return {
                    "status": "error",
                    "operation": operation,
                    "error_code": "insufficient_scope",
                    "message": "Gmail API returned 403 Forbidden (insufficient scope or permissions).",
                    "message_count": 0,
                    "emails": [],
                }
            return {
                "status": "error",
                "operation": operation,
                "error_code": f"gmail_http_{e.code}",
                "message": f"Gmail API request failed with HTTP {e.code}.",
                "message_count": 0,
                "emails": [],
            }
        except Exception as exc:
            logger.exception("[GmailFetch] req_id=%s unexpected error: %s", request_id, exc)
            return {
                "status": "error",
                "operation": operation,
                "error_code": "network_error",
                "message": f"Failed to reach Gmail API: {exc}",
                "message_count": 0,
                "emails": [],
            }


gmail_live = GmailLiveClient()


class GmailListener:
    """Manages reading user emails via live Gmail API with inbox_store index."""

    def fetch_inbox(self, max_results: int = 10) -> List[EmailMessage]:
        return inbox_store.list_emails(limit=max_results)

    def search_inbox(self, query: str) -> List[EmailMessage]:
        return inbox_store.search_emails(query=query)


gmail_listener = GmailListener()
