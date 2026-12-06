import uuid
import logging
from typing import List, Dict, Any
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_id, get_db
from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.schemas.agent import (
    ActionCard,
    AgentChatRequest,
    AgentChatResponse,
    ConfirmActionRequest,
    ActionResultResponse,
)
from app.config import settings
from ai_engine.agent import agent_core
from ai_engine.listeners.gmail_listener import gmail_live, gmail_listener

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post(
    "/chat",
    response_model=AgentChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Chat with LifeDesk AI Agent (Single Prompt)",
)
async def agent_chat_endpoint(
    payload: AgentChatRequest,
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> AgentChatResponse:
    """Frontend-ready single prompt endpoint:
    Accepts: { "prompt": "Pay my Torrent bill" }
    Returns: { "reply": "...", "action": { "action_id": "...", ... }, "source": "..." }
    """
    prompt = payload.prompt.strip()

    # 1. Retrieve evidence chunks for the user (skip stop-words)
    stop_words = {
        "the", "and", "for", "are", "but", "not", "you", "all", "can", "had",
        "her", "was", "one", "our", "out", "how", "who", "what", "when", "where",
        "why", "with", "this", "that", "from", "have", "has", "will", "your",
        "about", "tell", "show", "give", "please", "today", "there", "their",
    }
    query_terms = [
        t.strip("?.,!\"'").lower()
        for t in prompt.split()
        if len(t.strip("?.,!\"'")) > 2 and t.strip("?.,!\"'").lower() not in stop_words
    ]

    citations: List[Dict[str, Any]] = []
    if query_terms:
        stmt = (
            select(DocumentChunk, Document.filename)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(DocumentChunk.user_id == user_id)
        )
        res = await db.execute(stmt)
        rows = res.all()

        for c, filename in rows:
            text_lower = c.chunk_text.lower()
            if any(term in text_lower for term in query_terms):
                citations.append({
                    "document_id": str(c.document_id),
                    "filename": filename or "Uploaded Document",
                    "chunk_index": c.chunk_index,
                    "snippet": c.chunk_text,
                })

    # 2. Invoke AgentCore
    agent_output = agent_core.chat(
        user_id=user_id,
        message=prompt,
        session_id=payload.session_id or "default",
        citations=citations[:3],
    )

    action_card = None
    plan = agent_output.get("action_plan")
    if plan:
        details = plan.get("details", {})
        action_card = ActionCard(
            action_id=plan["action_id"],
            type=plan.get("tool_name", "action"),
            title=plan.get("summary", "Pending Action"),
            amount=details.get("Amount"),
            account=details.get("Account Reference"),
            requires_user_auth=plan.get("requires_auth_gate", False),
            auth_note=plan.get("auth_gate_message"),
        )

    # Determine concise human-readable source reference (never expose raw UUIDs)
    source = None
    email_keywords = ["email", "emails", "eamil", "eamils", "emial", "inbox", "mail", "mails", "gmail"]
    if agent_output.get("intent") == "greeting":
        source = None
    elif citations and not (agent_output.get("intent") == "read_mail" or any(k in prompt.lower() for k in email_keywords)):
        source = citations[0].get("filename") or "Uploaded Document"
    elif any(k in prompt.lower() for k in email_keywords):
        source = "Gmail Inbox"

    return AgentChatResponse(
        reply=agent_output["response"],
        action=action_card,
        source=source,
    )


@router.post(
    "/confirm-action",
    response_model=ActionResultResponse,
    status_code=status.HTTP_200_OK,
    summary="Confirm or cancel a pending ActionPlan",
)
async def confirm_action_endpoint(
    payload: ConfirmActionRequest,
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> ActionResultResponse:
    """Executes an action plan after explicit user confirmation,
    or cancels it if approved=False.
    """
    result = agent_core.confirm_action(
        action_id=payload.action_id,
        approved=payload.approved,
    )
    return ActionResultResponse(
        action_id=result.action_id,
        success=result.success,
        message=result.message,
        reference_number=result.reference_number,
        follow_up_suggested=result.follow_up_suggested,
    )


@router.get(
    "/pending-actions",
    response_model=List[Dict[str, Any]],
    status_code=status.HTTP_200_OK,
    summary="List all actions currently awaiting user confirmation",
)
async def get_pending_actions_endpoint(
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> List[Dict[str, Any]]:
    """Returns all action plans waiting for user approval."""
    return agent_core.get_pending_actions()


@router.get(
    "/mail/auth-url",
    summary="Get Google OAuth2 URL to authenticate Gmail",
)
async def get_google_auth_url():
    """Returns the Google authorization URL. Open this in your browser to grant LifeDesk email access."""
    if not settings.GOOGLE_CLIENT_ID:
        return {"error": "GOOGLE_CLIENT_ID is not configured in .env"}

    url = gmail_live.get_auth_url(
        client_id=settings.GOOGLE_CLIENT_ID,
        redirect_uri=settings.GOOGLE_REDIRECT_URI,
    )
    return {
        "auth_url": url,
        "instructions": "Open this auth_url in your browser, log in with your Google account, and click Allow.",
    }


@router.get(
    "/mail/callback",
    summary="OAuth callback handler for Google",
)
async def google_oauth_callback(code: str):
    """Callback triggered by Google after user authorizes their account.
    Exchanges code for tokens, saves refresh token to encrypted vault,
    fetches live messages, and indexes them for the LLM.
    """
    try:
        token_data = gmail_live.exchange_code_for_tokens(
            code=code,
            client_id=settings.GOOGLE_CLIENT_ID,
            client_secret=settings.GOOGLE_CLIENT_SECRET,
            redirect_uri=settings.GOOGLE_REDIRECT_URI,
        )
        access_token = token_data.get("access_token")
        refresh_token = token_data.get("refresh_token")
        if not access_token:
            return {"error": "Failed to obtain access token", "details": token_data}

        # Try to resolve user email address
        user_email = ""
        try:
            import urllib.request
            req = urllib.request.Request(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"}
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                uinfo = json.loads(resp.read().decode("utf-8"))
                user_email = uinfo.get("email", "")
        except Exception as e:
            logger.warning(f"Could not fetch user profile email: {e}")

        # Persist tokens in encrypted CredentialVault (never overwrites valid refresh_token with None)
        from ai_engine.vault.vault import vault
        vault.save_gmail_tokens(
            refresh_token=refresh_token,
            access_token=access_token,
            gmail_address=user_email,
            expires_in=token_data.get("expires_in"),
        )

        # Fetch recent live messages from user's actual Gmail inbox
        live_emails = gmail_live.fetch_live_messages(access_token=access_token, max_results=10)

        return {
            "status": "connected",
            "email_address": user_email,
            "message": f"Successfully connected to Gmail! Synced {len(live_emails)} live emails into your LifeDesk Agent.",
            "emails_synced": [{"id": e.id, "sender": e.sender, "subject": e.subject, "category": e.category} for e in live_emails],
        }
    except Exception as exc:
        logger.exception(f"OAuth token exchange failed: {exc}")
        return {"error": f"Authentication exchange failed: {exc}"}


@router.post(
    "/mail/sync",
    summary="Sync latest Gmail messages using saved refresh token",
)
async def sync_gmail_inbox():
    """Refreshes access token if needed and pulls latest emails via Gmail API."""
    from ai_engine.vault.vault import vault
    result = gmail_live.execute_gmail_query(
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        gmail_query="in:inbox",
        max_results=10,
        operation="sync_inbox",
    )
    if result["status"] != "success":
        return {
            "status": result.get("error_code", "error"),
            "message": result.get("message", "Failed to sync Gmail"),
        }

    live_emails = result["emails"]
    tokens = vault.get_gmail_tokens()
    return {
        "status": "synced",
        "email_address": tokens.gmail_address,
        "emails_count": len(live_emails),
        "emails": [{"id": e.id, "sender": e.sender, "subject": e.subject, "category": e.category} for e in live_emails],
    }



@router.get(
    "/mail/attachments/{filename}",
    summary="Download a safely stored PDF attachment from an email",
)
async def download_email_attachment(filename: str):
    """Serve a downloaded PDF attachment with strict path-traversal protection."""
    safe_name = Path(filename).name
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF attachments can be downloaded.")
    att_dir = Path(__file__).resolve().parents[3] / "storage" / "documents"
    target = (att_dir / safe_name).resolve()
    if not str(target).startswith(str(att_dir.resolve())) or not target.exists():
        raise HTTPException(status_code=404, detail="Attachment not found.")
    return FileResponse(path=str(target), media_type="application/pdf", filename=safe_name)
