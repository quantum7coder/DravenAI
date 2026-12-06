# LifeDesk AI — Agent Phase: Architecture & Task Specifications

**Document Purpose:** Defines the full architecture, six core agent tasks, decision
rules, tool contracts, and implementation plan for the LifeDesk AI Agent — the layer
that turns the local ML model (Qwen via Ollama) into an interactive personal
chief-of-staff that takes real actions on behalf of the user.

**Author:** LifeDesk AI Team
**Prerequisite:** AI Retrieval Engine benchmark PASS — achieved 29 Nov 2026.
(100% Field Accuracy · 100% No-Evidence Behaviour · 96.8% Recall@5)

---

## Table of Contents

1. [Vision & Identity](#1-vision--identity)
2. [Core Principles — Hard Rules](#2-core-principles--hard-rules)
3. [Credential Vault — Tiered Security](#3-credential-vault--tiered-security)
4. [The Six Agent Tasks](#4-the-six-agent-tasks)
   - [Task 1 — Read Mail](#task-1--read-mail)
   - [Task 2 — Manage Calendar](#task-2--manage-calendar)
   - [Task 3 — Pay Bills](#task-3--pay-bills)
   - [Task 4 — Chase Refunds](#task-4--chase-refunds)
   - [Task 5 — Book Appointments](#task-5--book-appointments)
   - [Task 6 — Fill Forms](#task-6--fill-forms)
5. [System Architecture](#5-system-architecture)
6. [Agent Core — How the Loop Works](#6-agent-core--how-the-loop-works)
7. [Tool Registry Interface](#7-tool-registry-interface)
8. [Conversation Memory Design](#8-conversation-memory-design)
9. [Qwen Model Integration](#9-qwen-model-integration)
10. [API Contracts for Backend](#10-api-contracts-for-backend)
11. [Implementation Timeline](#11-implementation-timeline)
12. [Security Checklist](#12-security-checklist)
13. [Files to NOT Touch](#13-files-to-not-touch)

---

## 1. Vision & Identity

LifeDesk AI is a **local-first personal chief-of-staff** — an AI agent that handles the
real administrative burden of your life: the emails you have to read, the bills you have
to track, the appointments you have to book, the forms you have to fill in again and again.

> "Trusted with real tasks. Careful with money. Careful with private data."

The agent runs entirely on the user's own machine (CPU/GPU) via Ollama. No personal data
leaves the device unless the user explicitly approves a network action (sending an email,
submitting a form). The AI Retrieval Engine (already built) gives the agent a grounded
memory of every document the user has ever uploaded — bills, letters, receipts, notices.

The agent operates as a **propose-then-confirm** system:
- It **proposes** every action before taking it.
- It **waits** for user approval.
- It **executes** only when approved.
- It **logs** every action it takes (success or failure).

---

## 2. Core Principles — Hard Rules

These rules are non-negotiable and must be enforced in every tool, every prompt, and
every execution path.

| # | Rule | What It Means |
|---|------|---------------|
| R1 | **Confirm Before Act** | Every real-world action (send email, pay bill, submit form) MUST show the user an ActionPlan with a [Confirm] / [Cancel] button. No exceptions. |
| R2 | **No Silent Authentication** | The agent NEVER touches banking PINs, OTPs, CVVs, UPI IDs, or passwords. User always types these themselves. The agent pauses and waits at every auth gate. |
| R3 | **Local Inference Only** | Qwen runs on-device via Ollama. User data never reaches an external AI API. |
| R4 | **Evidence Grounded** | Any agent response citing a fact from a document MUST include the source file name and page number. No hallucinated figures. |
| R5 | **No-Evidence = Stop** | If `insufficient_evidence = True` from the retrieval engine, the agent stops and tells the user exactly what information it cannot find. |
| R6 | **Credential Tiering** | The vault has three tiers. The agent reads Tier 1 silently, presents Tier 2 for review, and cannot access Tier 3 at all. |
| R7 | **Audit Everything** | Every action — attempted, confirmed, cancelled, or failed — is written to `agent_audit.log` with timestamp, user_id, action type, and outcome. |
| R8 | **Graceful Degradation** | If Qwen times out or returns a parse error, fall back to the deterministic rule-based extractor. Never crash silently. |

---

## 3. Credential Vault — Tiered Security

The Vault (`ai_engine/vault/`) is an encrypted local file that stores the personal data
the agent is authorised to use. It is decrypted only in memory, never on disk in plaintext.
Encrypted with `cryptography.fernet`, key derived from the user's master passphrase.

```
TIER 1 — Agent Autonomous
(Agent reads and uses these without asking the user)
├── full_name
├── preferred_name / salutation
├── phone_number (primary)
├── home_address (street, city, postcode, country)
├── email_address (primary)
├── date_of_birth
├── nationality
├── employer / job title (optional)
└── emergency contact name + phone

TIER 2 — Agent Presents, User Confirms
(Agent drafts what it will submit; user reviews and clicks [Confirm] before anything is sent)
├── national_id_number (Aadhaar, CNIC, PhilSys, etc.)
├── passport_number
├── driver_license_number
├── health insurance member ID
└── employee/student ID number

TIER 3 — User Only — Agent Has Zero Access
(Agent cannot read, propose, fill, or reference these. Period.)
├── UPI ID / UPI PIN
├── bank account number / IBAN / IFSC
├── credit or debit card number / CVV / expiry
├── any OTP or 2FA code
├── any password or PIN
└── any biometric data
```

**Vault response when Tier 3 is needed:**
```
I need a payment credential to complete this action, but I am not
permitted to handle financial authentication data. Please complete
this step yourself — I will wait and then confirm the outcome with you.
```

---

## 4. The Six Agent Tasks

---

### Task 1 — Read Mail

**What it does:** Monitors the user's Gmail inbox continuously. Classifies new emails,
extracts key information, summarises threads, and surfaces relevant actions in the chat UI.

**Sub-capabilities:**

| Sub-task | Agent Authority | User Required? |
|----------|----------------|----------------|
| Read and display incoming email | Autonomous | No |
| Classify email type (bill / appointment / booking / promo / personal) | Autonomous | No |
| Summarise long email threads | Autonomous | No |
| Auto-index bill or notice emails into AI Retrieval Engine | Autonomous | No |
| Label / archive / mark as read | Proposes ActionPlan | Yes — [Confirm] |
| Draft a reply | Drafts and shows to user | Yes — [Confirm] before send |
| Send a reply | NEVER autonomous | Yes — explicit [Send] button |
| Unsubscribe from promotional sender | Proposes ActionPlan | Yes — [Confirm] |

**Email Classification Map (feeds AI Retrieval Engine):**

```
bill / invoice          → extract_document() → index into retrieval engine
appointment_notice      → extract due_date, provider → add to Calendar task queue
booking_confirmation    → extract reference number → store in Vault notes
refund_notification     → trigger Chase Refund task flow
promotional             → flag; do NOT index; offer to unsubscribe
personal                → summarise only; never auto-index without user permission
```

**Gmail Listener — Polling Behaviour:**
- Polls every **60 seconds** (adjustable in `listener_config.py`).
- Uses Gmail API with OAuth2 (token stored in OS keychain, never plaintext).
- Applies label filter: skip `CATEGORY_PROMOTIONS` unless user opts in.
- Pushes to `event_queue.py` for agent_core to process one at a time.

**Example Flow:**

```
[NEW EMAIL DETECTED]
From:    billing@meralco.com.ph
Subject: Your April 2025 Electric Bill — PHP 8,506.68

Agent surfaces in chat:
─────────────────────────────────────────
 New email from MERALCO (billing@meralco.com.ph)
 "Your April 2025 Electric Bill is Ready"
 Total Due: PHP 8,506.68  •  Due: 21 Apr 2025

 I have extracted and indexed this bill.
 Source: Email body, 29 Nov 2026

 What would you like to do?
 [View Full Email]  [Remind Me 3 Days Before Due]
 [Pay This Bill]    [Archive]
─────────────────────────────────────────
```

---

### Task 2 — Manage Calendar

**What it does:** Reads, creates, updates, and monitors the user's Google Calendar.
Sends proactive reminders before upcoming events and due dates extracted from documents.

**Sub-capabilities:**

| Sub-task | Agent Authority | User Required? |
|----------|----------------|----------------|
| Read upcoming events | Autonomous | No |
| Check availability for a proposed time | Autonomous | No |
| Create a new event (meeting, appointment) | Proposes ActionPlan | Yes — [Confirm] |
| Edit or reschedule existing event | Proposes ActionPlan | Yes — [Confirm] |
| Delete an event | Proposes ActionPlan | Yes — [Confirm] |
| Set a reminder from a bill due date | Proposes ActionPlan | Yes — [Confirm] |
| Send a calendar invite to another person | Proposes ActionPlan | Yes — [Confirm] |
| Proactive "you have X due in 3 days" alert | Autonomous push to chat | No |

**Due-Date Reminder Engine:**
- Every time a document is indexed with a `due_date` field, the agent registers a reminder.
- Default reminder schedule: **7 days before**, **3 days before**, **1 day before**.
- User can customise the schedule per-document or globally.
- Reminders fire via the event_queue and appear as a chat notification.

**Example Flow:**

```
You: Schedule a dentist appointment for next Tuesday at 10am at City Dental Clinic

Agent:
─────────────────────────────────────────
 CALENDAR EVENT PLAN

 Title:    Dentist Appointment
 Location: City Dental Clinic
 Date:     Tue 3 Dec 2026
 Time:     10:00 AM – 11:00 AM (estimated 1hr)
 Reminder: 1 day before, 1 hour before

 Shall I add this to your calendar?
 [Add to Calendar]  [Cancel]  [Change Time]
─────────────────────────────────────────

You: Add to Calendar

Agent: Done. Event added. I'll remind you on Mon 2 Dec and
       Tue 3 Dec at 9am.
```

---

### Task 3 — Pay Bills

**What it does:** Tracks all bills the user owes (from documents and emails), monitors
due dates, and assists the user in initiating payment — but NEVER completes the payment
transaction itself. The agent prepares everything up to the payment gate; the user
handles all authentication.

**Sub-capabilities:**

| Sub-task | Agent Authority | User Required? |
|----------|----------------|----------------|
| List all bills and their due dates | Autonomous | No |
| Identify overdue bills | Autonomous push alert | No |
| Look up biller payment portal URL | Autonomous | No |
| Pre-fill biller reference number, account number | Tier 1 Vault | No |
| Open payment page in browser | Proposes ActionPlan | Yes — [Confirm] |
| Fill non-payment form fields (name, address, account ref) | Autonomous fill | No |
| Enter payment amount in form | Proposes, shows amount | Yes — [Confirm] amount |
| Enter UPI PIN / card number / OTP | BLOCKED — Tier 3 | Never |
| Confirm payment was successful (read confirmation email) | Autonomous | No |

**Bill Tracking Workflow:**

```
Document/Email Indexed
         │
         ▼
AI Retrieval Engine extracts:
  - issuer, amount, due_date, account_reference_masked, currency
         │
         ▼
Agent registers bill in BillTracker (in-memory + PostgreSQL via backend)
         │
   ┌─────┴──────────────────────────┐
   │                                │
   ▼ (due_date > 7 days)            ▼ (due_date <= 7 days)
No action yet                Proactive chat alert:
                              "MERALCO bill of PHP 8,506.68
                               is due in 3 days. Pay now?"
                                       │
                               User: "Yes, help me pay"
                                       │
                                       ▼
                               Agent opens biller portal URL
                               Pre-fills: Account No, Name, Amount
                                       │
                               Pauses at payment authentication gate:
                               "Please enter your UPI PIN / card
                                details to complete the payment.
                                I'll wait here."
                                       │
                               User completes auth manually
                                       │
                               Agent reads confirmation email:
                               "Payment confirmed. Receipt saved."
```

**Hard Boundary — Payment Auth Gate:**

```
When the agent reaches any field that requires financial authentication:

  AGENT OUTPUT:
  "I have filled in all the details I'm allowed to handle:
   - Account Reference: 2021581136
   - Amount: PHP 8,506.68
   - Biller: MERALCO

   The next step requires your payment credentials.
   I cannot and will not handle this.
   Please complete the payment yourself and let me know
   when it's done so I can record the confirmation."
```

---

### Task 4 — Chase Refunds

**What it does:** Tracks refund claims the user is owed, monitors their status via email,
drafts follow-up emails, and escalates when deadlines are missed — all with user approval
before anything is sent.

**Sub-capabilities:**

| Sub-task | Agent Authority | User Required? |
|----------|----------------|----------------|
| Detect refund-related emails | Autonomous | No |
| Log a refund claim (amount, merchant, expected date) | Autonomous after user confirms the claim | Yes — [Confirm] initial claim |
| Monitor inbox for refund status updates | Autonomous | No |
| Calculate how many days since refund was initiated | Autonomous | No |
| Draft a follow-up / chase email | Drafts and shows to user | Yes — [Confirm] before send |
| Send the chase email | Only with explicit approval | Yes — [Send] button |
| Escalate to consumer forum (draft complaint letter) | Proposes with draft | Yes — [Confirm] |
| Mark refund as received | Autonomous when confirmation email detected | Notifies user |

**Refund Chasing Workflow:**

```
User: "I returned a jacket to Zara 12 days ago. Chase my refund."
         │
         ▼
Agent:
  "Got it. Here's what I know:
   Refund initiated: 17 Nov 2026 (from your email)
   Expected window: 7–10 business days
   Status: OVERDUE (12 days elapsed)

   I'll draft a follow-up email to Zara customer support.
   Would you like to review it?"

User: "Yes"

Agent shows draft:
─────────────────────────────────────────
 DRAFT EMAIL — Review before sending

 To:      customercare@zara.com
 Subject: Follow-up: Refund for Order #ZR-2026-88123

 Dear Zara Customer Care,

 I am writing to follow up on my return for Order #ZR-2026-88123,
 initiated on 17 November 2026. As of today (29 November), I have
 not received the refund of INR 3,499 to my original payment method.

 Could you please provide an update on the status of this refund?

 Regards,
 [Your Name from Vault Tier 1]
 [Your Phone from Vault Tier 1]

 [Send This Email]  [Edit]  [Cancel]
─────────────────────────────────────────
```

**Refund Status Tracking States:**

```
PENDING    → Claim logged, awaiting confirmation from merchant
OVERDUE    → Past expected date; agent triggers chase prompt
CHASED     → Follow-up email sent; monitoring for response
ESCALATED  → Complaint letter drafted / sent to consumer forum
RECEIVED   → Confirmation email detected; mark resolved
DISPUTED   → User confirmed refund not received despite merchant claim
```

---

### Task 5 — Book Appointments

**What it does:** Understands the user's intent to book a slot at any service provider
(doctor, dentist, salon, restaurant, hotel) — finds availability where possible,
pre-fills booking forms with Vault Tier 1 data, and submits only after user confirms.

**Sub-capabilities:**

| Sub-task | Agent Authority | User Required? |
|----------|----------------|----------------|
| Understand booking intent from natural language | Autonomous | No |
| Search for providers near user (via Maps API or web search) | Autonomous | No |
| Check provider availability via API (where available) | Autonomous | No |
| Build a human-readable ActionPlan for the booking | Autonomous | No |
| Pre-fill form fields (name, phone, email, date, time) | Vault Tier 1 (autonomous) | No |
| Present the complete booking plan to user | Always | Yes — [Confirm] |
| Submit the booking form | Only after [Confirm] | Yes |
| Present booking confirmation to user | Autonomous | No |
| Add confirmed booking to Calendar | Proposes | Yes — [Confirm] |
| Handle booking failure / alternative slots | Proposes alternatives | Yes — user picks |

**Supported Booking Categories (Phase 1):**

```
Category              Booking Method              Auth Tier
─────────────────────────────────────────────────────────
Restaurant            OpenTable API / web form    Tier 1 only
Doctor / Clinic       Web form + phone callback   Tier 1 only
Dentist               Web form + phone callback   Tier 1 only
Salon / Spa           Web form or phone           Tier 1 only
Hotel                 Web form                    Tier 1 (identity) + Tier 3 (payment) *
Taxi / Ride           App API (Ola, Grab, etc.)   Tier 1 only
Flight (search only)  Web search, no booking      User books manually
```

> *Hotel payments: Agent fills name/address fields, then pauses at card/UPI field.

**Booking ActionPlan Template:**

```
BOOKING PLAN — [Venue Name]
─────────────────────────────────────────
Type:         [Doctor Appointment / Restaurant / etc.]
Venue:        [Name]
Address:      [Address]
Date:         [Day, DD Mon YYYY]
Time:         [HH:MM AM/PM]
Duration:     [Estimated]
Party/Guests: [Number if applicable]
Special Note: [Any user instruction e.g. "window table", "Dr. Singh"]

Filled from your profile:
  Name:   [Vault Tier 1]
  Phone:  [Vault Tier 1]
  Email:  [Vault Tier 1]

After booking:
  → Confirmation will be saved
  → Calendar event will be created (pending your approval)
─────────────────────────────────────────
[Confirm Booking]  [Cancel]  [Edit Details]
```

---

### Task 6 — Fill Forms

**What it does:** Whenever the user needs to fill out any official or service form —
government portals, insurance claims, job applications, complaint forms — the agent
reads what it needs from the Vault and the AI Retrieval Engine (past documents), drafts
all answers, and presents the completed form for user review before submission.

**Sub-capabilities:**

| Sub-task | Agent Authority | User Required? |
|----------|----------------|----------------|
| Understand which form needs to be filled | Autonomous | No |
| Pull personal details from Vault Tier 1 | Autonomous | No |
| Pull document data from Retrieval Engine (e.g. account numbers, dates) | Autonomous | No |
| Present Tier 2 fields (ID numbers) for review before including | Always | Yes — [Confirm] |
| Map retrieved data to form fields | Autonomous | No |
| Show completed form draft to user | Always | Yes — review required |
| Submit the form | Only after [Confirm] | Yes |
| Handle required Tier 3 fields | Blocked — instructs user | Yes — user fills manually |
| Save submission confirmation | Autonomous | No |

**Form Fill Workflow:**

```
User: "Fill in my insurance claim form for my doctor visit last week"
         │
         ▼
Agent gathers from AI Retrieval Engine:
  - Doctor name: City Healthcare, Dr. Meera Patel
  - Visit date: 22 Nov 2026
  - Appointment reference: APT-2026-0892
  - Amount claimed: INR 1,200

Agent gathers from Vault Tier 1:
  - Full name, DOB, address, phone, email

Agent gathers from Vault Tier 2 (shows for confirmation):
  - Health insurance member ID: [XXXXXXX]
  "I need to include your insurance member ID. Is this correct?"
  [Yes, Use This]  [Enter Different ID]
         │
         ▼
Agent presents completed form draft:
─────────────────────────────────────────
 FORM DRAFT — Insurance Claim

 Claimant Name:     [Name]
 Date of Birth:     [DOB]
 Member ID:         [Insurance ID — Tier 2, confirmed above]
 Contact Number:    [Phone]
 Email:             [Email]

 Doctor Visited:    Dr. Meera Patel, City Healthcare
 Date of Visit:     22 Nov 2026
 Diagnosis Code:    (leave blank — user to fill)
 Amount Claimed:    INR 1,200.00
 Payment Method:    [Blocked — user fills bank details manually]

 [Submit Form]  [Edit]  [Cancel]
─────────────────────────────────────────

After submission:
  Agent saves the confirmation reference.
  Agent asks: "Shall I set a reminder to follow up in 15 days
               if you haven't heard back?"
```

**Form Categories Supported (Phase 1):**

```
Insurance claim forms
Government service forms (utility transfer, address change)
Hospital / clinic registration forms
Complaint / feedback forms (consumer forums)
Job / internship application forms (pre-fills personal section only)
Hotel / event registration forms
School / university application personal sections
```

---

## 5. System Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         LifeDesk AI — Full Stack                         │
│                                                                           │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │                        AGENT LAYER                               │    │
│  │                                                                   │    │
│  │  ┌──────────┐   ┌─────────────┐   ┌────────────────────────┐   │    │
│  │  │ Chat UI  │◄──│ Agent Core  │──►│   Tool Registry         │   │    │
│  │  │(Frontend)│   │(Qwen/Ollama)│   │  Task 1: Read Mail      │   │    │
│  │  └──────────┘   └──────┬──────┘   │  Task 2: Calendar       │   │    │
│  │                         │          │  Task 3: Pay Bills      │   │    │
│  │                         │          │  Task 4: Chase Refunds  │   │    │
│  │                         │          │  Task 5: Book Appts     │   │    │
│  │                         │          │  Task 6: Fill Forms     │   │    │
│  │                         │          └────────────┬───────────┘   │    │
│  │                         │                       │                │    │
│  │                 ┌───────▼───────┐       ┌───────▼───────┐       │    │
│  │                 │ AI Retrieval  │       │ Credential     │       │    │
│  │                 │ Engine        │       │ Vault          │       │    │
│  │                 │ (ai_engine/)  │       │ Tier 1/2/3     │       │    │
│  │                 └───────────────┘       └───────────────┘       │    │
│  │                                                                   │    │
│  │  ┌────────────────────────────────────────────────────────┐     │    │
│  │  │               EVENT LISTENERS                           │     │    │
│  │  │  Gmail Watcher · Calendar Watcher · Due-Date Monitor   │     │    │
│  │  └────────────────────────────────────────────────────────┘     │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│                                                                           │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │                    BACKEND LAYER (Member 2)                      │    │
│  │   FastAPI · PostgreSQL · pgvector · JWT Auth · Document Store    │    │
│  └─────────────────────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────────────────────┘
```

**New folders to create:**

```
ai_engine/
├── agent/
│   ├── __init__.py
│   ├── agent_core.py          # Main chat loop, intent routing, memory window
│   ├── intent_parser.py       # Classifies: query | read_mail | calendar | pay_bill |
│   │                          #             chase_refund | book | fill_form | clarify
│   ├── tool_registry.py       # Maps intent → Tool class
│   ├── conversation.py        # Sliding window conversation history (10 turns, 8k ctx)
│   ├── response_builder.py    # Formats responses with evidence citations
│   ├── action_plan.py         # ActionPlan and ActionResult Pydantic models
│   └── prompts/
│       ├── system_prompt.md
│       ├── action_confirm_prompt.md
│       ├── email_digest_prompt.md
│       ├── refund_chase_prompt.md
│       └── form_fill_prompt.md
│
│   └── tools/
│       ├── __init__.py
│       ├── base_tool.py               # Abstract base class
│       ├── email_tools.py             # Task 1: Gmail read / classify / draft / archive
│       ├── calendar_tools.py          # Task 2: Google Calendar CRUD + reminders
│       ├── bill_payment_tools.py      # Task 3: Bill tracking + payment flow up to auth gate
│       ├── refund_tools.py            # Task 4: Refund tracking + chase email drafting
│       ├── booking_tools.py           # Task 5: Appointment / reservation booking
│       └── form_fill_tools.py         # Task 6: Form detection + field mapping + submission
│
├── vault/
│   ├── __init__.py
│   ├── vault.py               # Encrypted read/write
│   ├── vault_schema.py        # PersonalProfile, BillingAddress Pydantic models
│   └── vault_policy.py        # Tier 1/2/3 enforcement
│
└── listeners/
    ├── __init__.py
    ├── gmail_listener.py      # Gmail API OAuth2 polling loop
    ├── calendar_listener.py   # Google Calendar event watcher
    ├── event_queue.py         # Thread-safe FIFO for agent_core
    └── listener_config.py     # Poll intervals, label filters, reminder schedules
```

---

## 6. Agent Core — How the Loop Works

```
User sends a message (or Event Listener pushes a new event)
         │
         ▼
intent_parser.py classifies:
  ┌──────────────────────────────────────────────────────────┐
  │ query       → retrieval only, no action                  │
  │ read_mail   → Task 1 tools                               │
  │ calendar    → Task 2 tools                               │
  │ pay_bill    → Task 3 tools                               │
  │ chase_refund→ Task 4 tools                               │
  │ book        → Task 5 tools                               │
  │ fill_form   → Task 6 tools                               │
  │ clarify     → agent asks a follow-up question            │
  └──────────────────────────────────────────────────────────┘
         │
         ▼
AI Retrieval Engine called:
  search_documents(user_id, query, mode="hybrid", top_k=5)
  → returns grounded context chunks with page citations
         │
         ▼
Qwen model generates response or ActionPlan
(prompt = SYSTEM + VAULT_SUMMARY + EVIDENCE + HISTORY + USER_MSG)
         │
   ┌─────┴──────────────────┐
   ▼                        ▼
(query intent)        (action intent)
Return grounded       Build ActionPlan
response to chat      Show to user in chat
                           │
                   ┌───────┴────────┐
                   ▼                ▼
             [Confirm]          [Cancel]
                   │                │
                   ▼                ▼
           tool.execute()      log cancellation
           (approved=True)     return to idle
                   │
                   ▼
           write to agent_audit.log
           return result to chat
```

---

## 7. Tool Registry Interface

Every task tool inherits from `BaseTool`:

```python
from abc import ABC, abstractmethod
from pydantic import BaseModel
from typing import Optional

class ActionPlan(BaseModel):
    tool_name: str
    summary: str                  # One-line human description shown in chat
    details: dict                 # Key-value pairs shown in the confirmation card
    credential_tier_needed: int   # 1, 2, or 3
    is_reversible: bool           # Can the action be undone?
    estimated_duration: str       # e.g. "< 30 seconds"

class ActionResult(BaseModel):
    success: bool
    message: str                  # Human-readable outcome
    reference_number: Optional[str] = None
    follow_up_suggested: Optional[str] = None

class BaseTool(ABC):
    name: str
    description: str
    task_number: int              # 1-6, maps to the six agent tasks
    requires_confirmation: bool = True
    credential_tier_needed: int = 1

    @abstractmethod
    def plan(self, context: dict) -> ActionPlan:
        """
        Build and return the ActionPlan to show the user BEFORE execution.
        Must NOT perform any external action.
        """

    @abstractmethod
    def execute(self, context: dict, approved: bool) -> ActionResult:
        """
        Execute only if approved=True.
        If approved=False, log and return cancelled result immediately.
        """
```

---

## 8. Conversation Memory Design

Safe for Qwen 2.5:1.5b (8k token context window):

```
Memory Window Composition (per turn):
├── System Prompt ............. ~500 tokens  (static, loaded once)
├── Vault Identity Summary .... ~100 tokens  (name, city — injected once per session)
├── Retrieved Evidence ........ ~700 tokens  (top 3 chunks from retrieval engine)
├── Conversation History ...... ~4000 tokens (last 10 turns, sliding)
└── Current User Message ...... ~500 tokens
                                ────────────
                       Total ≈  5800 tokens  (safe, 200-token buffer)
```

**When history exceeds 10 turns:**
1. Qwen summarises the oldest 5 turns into a 1-paragraph memory note.
2. The 5 raw turns are replaced by that summary.
3. Context window stays flat across long sessions.

---

## 9. Qwen Model Integration

Using `qwen2.5:1.5b` via local Ollama. Chat API (not generate):

```python
def call_qwen(messages: list[dict], stream: bool = True) -> requests.Response:
    return requests.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": "qwen2.5:1.5b",
            "messages": messages,   # [{"role": "system"|"user"|"assistant", "content": "..."}]
            "stream": stream,
            "options": {
                "num_predict": 1024,
                "temperature": 0.3,  # Factual precision over creativity
                "top_p": 0.9,
                "stop": ["<|im_end|>", "</tool_call>"]
            }
        },
        stream=stream,
        timeout=90,
    )
```

**Timeout fallback:** If Qwen does not respond in 90s, fall back to deterministic
extractor from `ai_engine/extraction/extractor.py` and return the structured result
directly — no hallucination risk.

---

## 10. API Contracts for Backend

New endpoints the backend needs to wire up for the agent:

```
POST   /api/agent/chat
       Body:  { user_id, message, session_id }
       Returns: Streamed agent response (SSE / chunked)

POST   /api/agent/confirm-action
       Body:  { user_id, action_id, approved: bool, edits: dict? }
       Returns: { result: ActionResult }

GET    /api/agent/pending-actions
       Returns: [ ActionPlan ] (all actions awaiting user confirmation)

POST   /api/agent/vault/setup
       Body:  { user_id, tier1: {...}, tier2: {...} }
       Returns: { success: bool }

GET    /api/agent/events
       Returns: [ AgentEvent ] (new emails, reminders, refund updates)

POST   /api/agent/listeners/enable
       Body:  { user_id, listener: "gmail"|"calendar", enabled: bool }
       Returns: { success: bool, next_poll: datetime }

GET    /api/agent/bills/tracker
       Returns: [ Bill ] with status: pending | due_soon | overdue | paid

GET    /api/agent/refunds/tracker
       Returns: [ Refund ] with status: pending | overdue | chased | received

GET    /api/agent/audit-log
       Returns: [ AuditEntry ] (all actions taken, with timestamps and outcomes)
```

---

## 11. Implementation Timeline

| Date | Module | Deliverable |
|------|--------|-------------|
| **29 Nov (Today)** | Retrieval Engine | All benchmarks PASS. Done. |
| **30 Nov** | Agent Core + Intent Parser | Qwen chat loop working end-to-end, intent routing live |
| **1 Dec** | Credential Vault | Encrypted Tier 1/2/3 store; enforced in every tool |
| **2 Dec** | Task 1 — Read Mail | Gmail listener live; email classification + indexing |
| **3 Dec** | Task 2 — Calendar | Google Calendar CRUD; due-date reminders from bills |
| **4 Dec** | Task 3 — Pay Bills | Bill tracker; pre-fill + payment gate handoff to user |
| **5 Dec** | Task 4 — Chase Refunds | Refund tracker; auto-draft chase email; status monitor |
| **6 Dec** | Task 5 — Book Appointments | Booking flow with ActionPlan; confirmation + calendar add |
| **7 Dec** | Task 6 — Fill Forms | Form mapper; Tier 1/2 field fill; submission + save |
| **8 Dec** | Integration | Full end-to-end: email → extract → bill → pay → confirm |
| **9 Dec** | Hardening | Audit log review, security scan, edge cases, performance |

---

## 12. Security Checklist

Before the agent phase goes live:

- [ ] Vault is encrypted at rest (Fernet, key from passphrase — never stored on disk).
- [ ] Master passphrase held in memory only for duration of session.
- [ ] All six task tools write to `agent_audit.log` on every execution attempt.
- [ ] No tool's `execute()` is reachable without `approved=True` being explicitly set.
- [ ] Gmail OAuth2 token stored in OS keychain (Windows Credential Manager on dev machine).
- [ ] Ollama binds only to `127.0.0.1` — not reachable on LAN.
- [ ] All user messages pass through `ai_engine/safety/injection.py` before reaching Qwen.
- [ ] Booking and form submission use an isolated `requests.Session` — not the user's browser cookies.
- [ ] Tier 3 field access attempt triggers an audit log entry even when blocked.
- [ ] Refund chase emails display full draft in chat before any `send()` call is made.
- [ ] Bill payment flow never calls any payment API — it opens the biller URL and stops.

---

## 13. Files to NOT Touch

Owned by other team members:

```
backend/     ← Backend member (FastAPI, PostgreSQL, Auth)
frontend/    ← Frontend member (React/Next UI)
storage/     ← Backend managed
```

All agent code lives exclusively under:

```
ai_engine/agent/
ai_engine/vault/
ai_engine/listeners/
```

---

*LifeDesk AI — Agent Phase Instructions — Updated 29 Nov 2026*
*"Trusted with real tasks. Careful with money. Careful with private data."*
