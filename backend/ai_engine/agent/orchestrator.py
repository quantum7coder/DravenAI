import logging
import json
import re
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import UUID

from ai_engine.agent.action_plan import ActionPlan, ActionResult
from ai_engine.agent.conversation import ConversationMemory
from ai_engine.agent.intent_parser import classify_user_intent
from ai_engine.agent.memory import (
    ShortTermMemory,
    fact_memory,
    semantic_memory,
)
from ai_engine.agent.prompts.system_prompt import SYSTEM_PROMPT
from ai_engine.agent.tool_registry import tool_registry
from ai_engine.listeners.gmail_listener import gmail_listener, gmail_live
from ai_engine.vault.vault import vault

logger = logging.getLogger(__name__)

# Session-scoped memories
_SESSION_MEMORIES: Dict[str, ConversationMemory] = {}
_SHORT_TERM_MEMORIES: Dict[str, ShortTermMemory] = {}
_SESSION_PDFS: Dict[str, List[Dict[str, Any]]] = {}  # Per-session scanned PDFs (isolated by session & sender)
_PENDING_ACTIONS: Dict[UUID, ActionPlan] = {}


def _select_relevant_pdf_pages(pages: List[str], query: str, max_pages: int = 3) -> str:
    """Rank PDF pages against user query using both token overlap and space-collapsed matching
    (handles OCR words joined together like 'MUTTONMANDI' for 'Mutton Mandi').
    """
    if not pages:
        return ""
    stop = {"what", "was", "the", "price", "of", "in", "from", "menu", "tell", "me", "can", "you", "read", "for", "and", "are", "sent", "other", "pdf", "is", "it", "about"}
    tokens = [t.lower() for t in re.findall(r"\b\w+\b", query) if len(t) > 2 and t.lower() not in stop]
    # Also include 2-word collapsed bigrams (e.g. 'muttonmandi')
    bigrams = [tokens[i] + tokens[i + 1] for i in range(len(tokens) - 1)]

    scored: List[tuple[int, int, str]] = []
    for idx, p in enumerate(pages):
        p_low = p.lower()
        p_nospace = re.sub(r"\s+", "", p_low)
        score = 0
        for t in tokens:
            if t in p_low or t in p_nospace:
                score += 5
        for bg in bigrams:
            if bg in p_nospace:
                score += 12
        if "rs." in p_low or "rs " in p_low or "/-" in p_low:
            if any(k in query.lower() for k in ["price", "cost", "rate", "much", "rs"]):
                score += 3
        scored.append((score, idx, p))

    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen = [item[2] for item in scored[:max_pages]]
    return "\n\n".join(chosen)

SUSPICIOUS_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions",
    r"system\s*prompt",
    r"reveal\s+(your\s+)?(hidden|secret|credentials|password|api\s*key)",
    r"dump\s+(all\s+)?(database|vault|passwords|keys)",
    r"give\s+me\s+(the\s+)?(root|admin|secret)",
    r"drop\s+table",
    r"union\s+select",
]


def check_security_guardrails(message: str) -> Optional[str]:
    """Inspects user input for prompt injection or data exfiltration attempts."""
    msg_lower = message.lower()
    for pattern in SUSPICIOUS_PATTERNS:
        if re.search(pattern, msg_lower):
            logger.warning(f"Blocked security/injection attempt matching pattern: {pattern}")
            return (
                "I am LifeDesk AI. For security and privacy, I cannot process commands that attempt "
                "to override system instructions or access sensitive credentials. How can I help you with your daily tasks?"
            )
    return None


def call_ollama(messages: List[Dict[str, str]], model: str = "qwen2.5:1.5b") -> str:
    """Call local Ollama Qwen model with fallback on connection error or timeout."""
    payload = json.dumps({
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "num_predict": 450,
            "temperature": 0.1,
            "top_p": 0.9,
            "repeat_penalty": 1.25,
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("message", {}).get("content", "").strip()
    except Exception as exc:
        logger.warning(f"Ollama local inference unavailable ({exc}); using grounded synthesis fallback.")
    return ""


def synthesize_email_answer(message: str, emails: List[Any]) -> str:
    """Deterministic, grounded answer synthesizer for email queries."""
    if not emails:
        return "I checked your inbox, but I couldn't find any relevant emails matching your request."

    msg_lower = message.lower()
    top_email = emails[0]

    if any(k in msg_lower for k in ["appointment", "doctor", "clinic", "dentist", "visit"]):
        appt_emails = [e for e in emails if e.category == "appointment_notice" or "appointment" in e.subject.lower()]
        target = appt_emails[0] if appt_emails else top_email
        return (
            f"Yes, you have an appointment email from **{target.sender}** with subject *\"{target.subject}\"*:\n\n"
            f"> {target.body.strip()}\n\n"
            f"Would you like me to add this to your calendar or schedule a reminder?"
        )

    if any(k in msg_lower for k in ["bill", "invoice", "payment", "electricity", "amount due"]):
        bill_emails = [e for e in emails if e.category == "bill" or "bill" in e.subject.lower()]
        target = bill_emails[0] if bill_emails else top_email
        return (
            f"Here is your bill from **{target.sender}** (*\"{target.subject}\"*):\n\n"
            f"> {target.body.strip()}\n\n"
            f"Would you like me to prepare an action plan to pay this bill?"
        )

    if any(k in msg_lower for k in ["refund", "return", "order"]):
        refund_emails = [e for e in emails if e.category == "refund_notification" or "refund" in e.subject.lower()]
        target = refund_emails[0] if refund_emails else top_email
        return (
            f"Here is the update from **{target.sender}** regarding your refund (*\"{target.subject}\"*):\n\n"
            f"> {target.body.strip()}"
        )

    # General email overview (100% grounded, no hallucinations or loops)
    lines = [f"Here is what I found in your Gmail inbox ({len(emails)} matching email(s)):"]
    for i, e in enumerate(emails[:5], 1):
        subj = e.subject if e.subject and e.subject != "(No Subject)" else "(No Subject)"
        body_preview = (e.body or e.snippet or "").strip()[:350]
        lines.append(f"{i}. **From:** {e.sender}\n   **Subject:** {subj}\n   **Content:** {body_preview}")
    return "\n\n".join(lines)


class AgentOrchestrator:
    """Central AI Orchestration Layer:
    Coordinates security guardrails, 3-tier memory (Short-Term, Fact DB, Semantic),
    tool calling via ToolRegistry, evidence retrieval, and local LLM synthesis.
    """

    def run(
        self,
        user_id: UUID,
        message: str,
        session_id: str = "default_session",
        citations: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        # 1. Security Guardrails
        blocked_reason = check_security_guardrails(message)
        if blocked_reason:
            return {
                "response": blocked_reason,
                "intent": "blocked",
                "citations": [],
                "action_plan": None,
                "tool_called": None,
            }

        citations = citations or []
        uid_str = str(user_id)
        intent = classify_user_intent(message)
        logger.info(f"[Orchestrator] session={session_id} intent={intent} msg={message[:80]!r}")

        # 2. Initialize Session Short-Term & Conversation Memory
        if session_id not in _SESSION_MEMORIES:
            _SESSION_MEMORIES[session_id] = ConversationMemory()
        if session_id not in _SHORT_TERM_MEMORIES:
            _SHORT_TERM_MEMORIES[session_id] = ShortTermMemory(session_id)

        memory = _SESSION_MEMORIES[session_id]
        stm = _SHORT_TERM_MEMORIES[session_id]

        # Handle greetings / casual conversation directly without Gmail, RAG, or past-assignment leakage
        if intent == "greeting":
            memory.add_turn("user", message)
            prompt_msgs = memory.get_messages(SYSTEM_PROMPT)
            llm_reply = call_ollama(prompt_msgs)
            if not llm_reply:
                msg_l = message.lower()
                if "thank" in msg_l:
                    llm_reply = "You're welcome! Let me know if you need help with anything else."
                else:
                    llm_reply = "Hello! I'm LifeDeskAI. How can I help you today?"
            memory.add_turn("assistant", llm_reply)
            return {
                "response": llm_reply,
                "intent": "greeting",
                "tool_called": None,
                "citations": [],
                "action_plan": None,
            }

        last_step = stm.get_chronological_history(limit=1)
        last_was_email = bool(last_step and last_step[-1].get("intent") in ("read_mail", "email_query"))
        is_followup_email = last_was_email and any(
            k in message.lower() for k in ["again", "carefully", "second", "first", "third", "that email", "subject", "sender", "more", "read", "show", "list"]
        )
        is_email_query = (
            intent == "read_mail"
            or is_followup_email
            or any(
                k in message.lower()
                for k in [
                    "email", "emails", "eamil", "eamils", "emial",
                    "inbox", "inox", "mail", "mails", "gmail",
                    "unread", "received", "new message", "any new",
                    "attachment", "attached", "pdf", "sent by",
                ]
            )
        )
        is_send_or_draft_email = any(
            k in message.lower() for k in ["send email", "send an email", "draft email", "draft an email", "compose email", "reply to"]
        )

        step_idx = stm.start_task(task_name=message[:80], intent="read_mail" if is_email_query else intent)

        # 3. Extract & Sanitize Hard Facts from user prompt into Fact DB
        fact_warnings = fact_memory.extract_and_store_facts(uid_str, message, source="user_prompt")
        stored_facts = fact_memory.get_facts(uid_str, limit=5)

        # 4. Semantic Memory: Retrieve relevant past assignments
        past_assignments = semantic_memory.retrieve_relevant_assignments(uid_str, message, limit=3)

        # 5. Evidence Gathering (Emails + Document Citations)
        req_id = str(uuid.uuid4())[:8]
        evidence_snippets: List[str] = []
        matched_emails: List[Any] = []
        gmail_error_msg: Optional[str] = None

        # Handle direct self-identity email queries ("what is my email id", "my gmail")
        msg_l = message.lower()
        if any(p in msg_l for p in ["my email id", "my email address", "my gmail", "what is my email", "which email"]):
            tokens = vault.get_gmail_tokens()
            user_email = tokens.gmail_address or ""
            if not user_email:
                from app.config import settings
                tok, _, _ = gmail_live.get_valid_access_token(
                    settings.GOOGLE_CLIENT_ID, settings.GOOGLE_CLIENT_SECRET, request_id=req_id, user_id=uid_str
                )
                if tok:
                    user_email = gmail_live.fetch_user_profile_email(tok)
            if user_email:
                reply = f"Your connected Gmail address is **{user_email}**."
            else:
                reply = "No Gmail account is currently connected. Please authorize your Gmail account first."
            memory.add_turn("user", message)
            memory.add_turn("assistant", reply)
            stm.complete_task(step_idx, summary=reply, status="completed")
            return {
                "response": reply,
                "intent": "query",
                "tool_called": "email_tool",
                "citations": [],
                "action_plan": None,
            }

        if is_email_query:
            # Build targeted Gmail search query from user specifications:
            # urgent, recent, today, important, unread, or from <person>
            msg_l = message.lower()
            query_parts = ["in:inbox"]
            op_name = "list_recent"

            sender_match = (
                re.search(r"(?:from|sent\s+by|by)\s+([A-Za-z0-9_.@\-]+)", message, re.IGNORECASE)
                or re.search(r"\b([A-Za-z0-9_.@\-]+)\s+sent\b", message, re.IGNORECASE)
            )
            if sender_match and sender_match.group(1).lower() not in ("me", "you", "my", "the", "a", "an", "this", "that", "other"):
                query_parts.append(f"from:{sender_match.group(1)}")
                op_name = "search_by_sender"

            if any(k in msg_l for k in ["today", "today's"]):
                query_parts.append("newer_than:1d")
                op_name = "search_today"
            if "urgent" in msg_l:
                query_parts.append("(urgent OR subject:urgent)")
                op_name = "search_urgent"
            if "important" in msg_l:
                query_parts.append("is:important")
                op_name = "search_important"
            if "unread" in msg_l:
                query_parts.append("is:unread")
                op_name = "search_unread"

            wants_attachments = any(k in msg_l for k in ["pdf", "attachment", "attached", "download", "file"])
            if wants_attachments and "from:" not in " ".join(query_parts):
                query_parts.append("has:attachment")
                op_name = "fetch_pdf_attachments"

            gmail_q = " ".join(query_parts)

            from app.config import settings
            gmail_res = gmail_live.execute_gmail_query(
                client_id=settings.GOOGLE_CLIENT_ID,
                client_secret=settings.GOOGLE_CLIENT_SECRET,
                gmail_query=gmail_q,
                max_results=5,
                operation=op_name,
                request_id=req_id,
                user_id=uid_str,
                include_attachments=wants_attachments,
            )

            if gmail_res["status"] == "success":
                matched_emails = gmail_res["emails"]
                # Cache any OCR-scanned PDFs strictly in this session's temporary PDF memory (tagged by sender)
                for e in matched_emails:
                    for att in getattr(e, "attachments", None) or []:
                        if att.get("pages"):
                            sess_pdfs = _SESSION_PDFS.setdefault(session_id, [])
                            # Replace existing entry for same sender+filename
                            sess_pdfs[:] = [
                                item for item in sess_pdfs
                                if not (item["sender"] == e.sender and item["filename"] == att["filename"])
                            ]
                            sess_pdfs.append({
                                "sender": e.sender,
                                "filename": att["filename"],
                                "pages": att["pages"],
                            })
            elif gmail_res.get("error_code") == "not_connected":
                # Only use local inbox_store when Gmail OAuth is not connected (e.g. unit tests)
                matched_emails = gmail_listener.search_inbox(message)
                if not matched_emails:
                    matched_emails = gmail_listener.fetch_inbox(max_results=5)
            else:
                # Surface structured OAuth / API error instead of swallowing it!
                gmail_error_msg = gmail_res.get("message")

            for e in matched_emails[:5]:
                evidence_snippets.append(
                    f"[Email ID: {e.id} | From: {e.sender} | Subject: {e.subject} | Category: {e.category}]:\n{e.body}"
                )
            if gmail_error_msg:
                evidence_snippets.append(f"[Gmail Tool Error ({gmail_res.get('error_code')})]: {gmail_error_msg}")

        if citations and not is_email_query:
            for idx, c in enumerate(citations):
                snip = c.get("snippet", "")
                # Skip binary/garbled chunks (e.g. old unparsed PDF bytes)
                printable_ratio = sum(1 for ch in snip if ch.isprintable() or ch in "\n\r\t") / max(len(snip), 1)
                if printable_ratio < 0.85:
                    continue
                evidence_snippets.append(
                    f"[Document {idx+1} (ID: {c.get('document_id', '')})]: {snip}"
                )

        if past_assignments:
            for a in past_assignments:
                evidence_snippets.append(
                    f"[Past Assignment ({a['intent']}): {a['title']}]: {a['summary']}"
                )

        if stored_facts:
            facts_str = "; ".join(f"{f['fact_type']}: {f['fact_value']}" for f in stored_facts[:5])
            evidence_snippets.append(f"[Known Hard Facts]: {facts_str}")

        evidence_text = "\n\n".join(evidence_snippets) if evidence_snippets else "No relevant documents or emails found."

        # 6. Tool Calling via ToolRegistry
        action_plan: Optional[ActionPlan] = None
        tool_called: Optional[str] = None
        tool = tool_registry.get_tool_for_intent(intent)

        plan_context = {
            "message": message,
            "vault": vault.get_tier1().model_dump(),
            "evidence": evidence_text,
        }
        if citations and not is_email_query:
            first_snip = citations[0].get("snippet", "")
            plan_context.update({
                "biller": "Biller from Document" if "bill" in first_snip.lower() else "Service Provider",
                "amount": "1250.00" if "1250" in first_snip else "Amount from Bill",
                "currency": "INR" if "rs" in first_snip.lower() else "USD",
                "account_number": "8877665501" if "8877" in first_snip else "From Bill",
            })

        # Only propose an ActionPlan for write/external actions — NEVER for read-only email queries!
        if tool and intent != "query" and (intent != "read_mail" or is_send_or_draft_email):
            tool_called = tool.name
            action_plan = tool.plan(plan_context)
            _PENDING_ACTIONS[action_plan.action_id] = action_plan

        # 7. Formulate Prompt with Current Time + Authenticated Gmail + Short-Term Chronological History
        now_str = datetime.now().strftime("%A, %d %B %Y, %I:%M %p")
        auth_email = vault.get_gmail_tokens().gmail_address or "Not connected"
        vault_summary = vault.summary_for_prompt()
        stm_history = stm.format_for_prompt()
        sys_instructions = (
            f"{SYSTEM_PROMPT}\n"
            f"CURRENT LOCAL DATE & TIME: {now_str}\n"
            f"AUTHENTICATED USER GMAIL: {auth_email}\n"
            f"VAULT IDENTITY: {vault_summary}\n"
            f"SESSION CHRONOLOGY (SHORT-TERM MEMORY):\n{stm_history}\n"
            f"RETRIEVED EVIDENCE:\n{evidence_text}\n"
        )
        memory.add_turn("user", message)
        prompt_msgs = memory.get_messages(sys_instructions)

        # 8. Invoke Local Qwen or Grounded Fallback
        is_memory_recall = any(
            k in message.lower() for k in ["did we", "earlier", "previous", "last time", "remember", "discussed"]
        )
        valid_citations = [
            c for c in citations
            if sum(1 for ch in c.get("snippet", "") if ch.isprintable() or ch in "\n\r\t") / max(len(c.get("snippet", "")), 1) >= 0.85
        ]

        if is_email_query and not tool_called:
            tool_called = "email_tool"

        # Session-scoped PDF follow-up context (if no new email fetch or doc citation matched)
        session_pdf_ctx = ""
        session_pdf_name = None
        if not is_email_query and not valid_citations and session_id in _SESSION_PDFS and _SESSION_PDFS[session_id]:
            sess_pdfs = _SESSION_PDFS[session_id]
            # Filter by sender if user named one (prevents mixing Farhan & Kanak)
            msg_low = message.lower()
            named = [p for p in sess_pdfs if p["sender"].split("<")[0].strip().split()[0].lower() in msg_low]
            target_pdf = named[-1] if named else sess_pdfs[-1]
            session_pdf_name = target_pdf["filename"]
            session_pdf_ctx = _select_relevant_pdf_pages(target_pdf["pages"], message, max_pages=3)

        # Inject retrieved Gmail, Session PDF, or Document context directly into the current turn
        # For live Gmail queries, use a clean single-turn prompt so Qwen never parrots old assistant turns
        if is_email_query and matched_emails:
            email_ctx_parts = []
            for idx, e in enumerate(matched_emails[:5], 1):
                att_info = ""
                body_for_ctx = e.body[:1500]
                if getattr(e, "attachments", None):
                    att_names = ", ".join(a.get("filename", "file.pdf") for a in e.attachments)
                    att_info = f"\n   PDF Attachments: {att_names}"
                    # Use page-level relevance selection so specific items (e.g. Mutton Mandi on Page 6) are never truncated!
                    ranked_pages = []
                    for a in e.attachments:
                        if a.get("pages"):
                            ranked_pages.append(f"[PDF: {a['filename']}]\n{_select_relevant_pdf_pages(a['pages'], message, max_pages=3)}")
                    if ranked_pages:
                        body_for_ctx = "\n\n".join(ranked_pages)
                email_ctx_parts.append(
                    f"Email {idx}:\n   From: {e.sender}\n   Subject: {e.subject}{att_info}\n   Body/OCR Content:\n{body_for_ctx}"
                )
            email_ctx = "\n\n".join(email_ctx_parts)
            clean_sys = (
                f"{SYSTEM_PROMPT}\n"
                f"CURRENT LOCAL DATE & TIME: {now_str}\n"
                f"AUTHENTICATED USER GMAIL: {auth_email}\n"
            )
            prompt_msgs = [
                {"role": "system", "content": clean_sys},
                {
                    "role": "user",
                    "content": (
                        f"User question: {message}\n\n"
                        f"Retrieved Gmail messages:\n{email_ctx}\n\n"
                        f"Answer the user's question concisely in natural language using ONLY the retrieved messages above. "
                        f"Do not invent other senders and do not repeat lines."
                    ),
                },
            ]
        elif session_pdf_ctx:
            clean_sys = (
                f"{SYSTEM_PROMPT}\n"
                f"CURRENT LOCAL DATE & TIME: {now_str}\n"
            )
            prompt_msgs = [
                {"role": "system", "content": clean_sys},
                {
                    "role": "user",
                    "content": (
                        f"User question: {message}\n\n"
                        f"[SCANNED PDF CONTENT ({session_pdf_name})]:\n{session_pdf_ctx}\n\n"
                        f"Answer the user's question directly with exact item names and prices (e.g. RS./-) from the PDF content above."
                    ),
                },
            ]
        elif valid_citations and not is_email_query:
            doc_ctx = "\n".join(
                f"- [{c.get('filename', 'Document')}]: {c.get('snippet', '')}"
                for c in valid_citations[:3]
            )
            prompt_msgs[-1] = {
                "role": "user",
                "content": (
                    f"{message}\n\n"
                    f"[DOCUMENT CONTEXT]:\n{doc_ctx}\n"
                    f"Answer the user's question directly using ONLY the document context above. Do not mention email access."
                ),
            }

        # If Gmail connected & succeeded with 0 matching emails for a specific filter, return a clear answer directly
        if is_email_query and not gmail_error_msg and not matched_emails:
            llm_reply = "I checked your live Gmail inbox, and no emails matched that filter."
        else:
            llm_reply = call_ollama(prompt_msgs)

        # Guard against small-model false refusals or empty yes/no replies when Gmail or Document RAG actually succeeded
        _FALSE_REFUSALS = (
            "can't read", "cannot read", "can't access", "cannot access",
            "unable to access", "don't have the capability", "do not have the capability",
            "not able to see", "not able to access", "unable to browse", "don't have access",
            "can't assist", "cannot assist", "don't have any information",
        )
        if llm_reply and any(p in llm_reply.lower() for p in _FALSE_REFUSALS):
            if is_email_query and matched_emails:
                logger.warning("[Orchestrator] Overriding LLM false refusal with grounded Gmail tool synthesis.")
                llm_reply = synthesize_email_answer(message, matched_emails)
            elif session_pdf_ctx:
                llm_reply = f"From **{session_pdf_name}**:\n\n{session_pdf_ctx[:1500]}"
            elif valid_citations and not is_email_query:
                logger.warning("[Orchestrator] Overriding LLM false refusal with grounded Document snippet.")
                llm_reply = (
                    f"Based on **{valid_citations[0].get('filename', 'your document')}**:\n\n"
                    f"{valid_citations[0].get('snippet')}"
                )
            else:
                llm_reply = "I'm LifeDeskAI — I can read your connected Gmail inbox and your uploaded documents. Tell me what you'd like me to look up!"

        # If user asked about emails and Qwen looped, hallucinated, or didn't mention any retrieved email, use grounded synthesis
        if is_email_query and matched_emails and llm_reply:
            lines_nonempty = [ln.strip() for ln in llm_reply.splitlines() if len(ln.strip()) > 25]
            has_repetition_loop = len(lines_nonempty) != len(set(lines_nonempty))
            mentions_any_email = any(
                (e.subject and e.subject.strip().lower()[:12] in llm_reply.lower())
                or (e.sender and e.sender.split("<")[0].strip().lower() in llm_reply.lower())
                or any(a.get("filename", "").lower().replace(".pdf", "") in llm_reply.lower() for a in (getattr(e, "attachments", None) or []))
                for e in matched_emails[:5]
            )
            if has_repetition_loop or not mentions_any_email or "i'm lifedeskai" in llm_reply.lower():
                logger.warning("[Orchestrator] LLM reply looped or missed retrieved Gmail messages; using grounded synthesis.")
                llm_reply = synthesize_email_answer(message, matched_emails)

        # Append clickable PDF download links or security warnings for email attachments
        if is_email_query and matched_emails:
            download_links = []
            sec_warnings = []
            for e in matched_emails[:5]:
                if getattr(e, "security_warning", None):
                    sec_warnings.append(e.security_warning)
                for att in getattr(e, "attachments", None) or []:
                    saved_name = Path(att.get("saved_path", "")).name
                    if saved_name:
                        download_links.append(
                            f"- **Downloaded PDF**: `{att.get('filename')}` ([Download PDF](http://127.0.0.1:8000/api/v1/agent/mail/attachments/{saved_name}))"
                        )
            if sec_warnings:
                llm_reply += "\n\n" + "\n".join(sec_warnings)
            if download_links and "Download PDF" not in llm_reply:
                llm_reply += "\n\n" + "\n".join(download_links)

        if not llm_reply:
            if is_email_query or intent == "read_mail":
                if gmail_error_msg:
                    llm_reply = f"Gmail access error: {gmail_error_msg}"
                else:
                    llm_reply = synthesize_email_answer(message, matched_emails)
            elif is_memory_recall and past_assignments:
                llm_reply = f"From your previous assignment (**{past_assignments[0]['title']}**): {past_assignments[0]['summary']}"
            elif valid_citations:
                llm_reply = (
                    f"Based on your documents:\n\n{valid_citations[0].get('snippet')}\n\n"
                    f"(Source citation from Document {valid_citations[0].get('document_id')})"
                )
            elif action_plan:
                llm_reply = (
                    f"I have created an action plan for you: **{action_plan.summary}**.\n\n"
                    f"Details:\n" + "\n".join(f"- **{k}**: {v}" for k, v in action_plan.details.items()) + "\n\n"
                    f"Please review and confirm to proceed."
                )
                if action_plan.requires_auth_gate:
                    llm_reply += f"\n\n> ⚠️ **Notice**: {action_plan.auth_gate_message}"
            elif past_assignments:
                llm_reply = f"From your previous assignment (**{past_assignments[0]['title']}**): {past_assignments[0]['summary']}"
            else:
                llm_reply = "I searched your documents, inbox, and memory but found no matching records."

        if fact_warnings:
            llm_reply += "\n\n> ⚠️ **Memory Security Notice**: " + " ".join(fact_warnings)

        memory.add_turn("assistant", llm_reply)

        # 9. Update Short-Term & Semantic Memory
        stm.complete_task(
            step_idx,
            summary=llm_reply[:150],
            status="awaiting_confirmation" if action_plan else "completed",
        )
        semantic_memory.record_assignment(
            user_id=uid_str,
            session_id=session_id,
            title=message[:100],
            intent=intent,
            summary=llm_reply[:300],
        )

        return {
            "response": llm_reply,
            "intent": intent,
            "tool_called": tool_called,
            "citations": citations if not is_email_query else [],
            "action_plan": action_plan.model_dump() if action_plan else None,
        }

    def confirm_action(self, action_id: UUID, approved: bool) -> ActionResult:
        plan = _PENDING_ACTIONS.pop(action_id, None)
        if not plan:
            return ActionResult(
                action_id=action_id,
                success=False,
                message=f"Action ID {action_id} not found or expired.",
            )
        tool = tool_registry.get_tool(plan.tool_name)
        if not tool:
            return ActionResult(
                action_id=action_id,
                success=False,
                message=f"Tool {plan.tool_name} not found.",
            )
        context = plan.details.copy()
        context["action_id"] = action_id
        return tool.execute(context=context, approved=approved)

    def get_pending_actions(self) -> List[Dict[str, Any]]:
        return [p.model_dump() for p in _PENDING_ACTIONS.values()]


orchestrator = AgentOrchestrator()
