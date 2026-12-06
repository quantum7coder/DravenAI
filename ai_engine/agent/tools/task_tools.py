from typing import Dict, Any
from uuid import uuid4
from ai_engine.agent.tools.base_tool import BaseTool
from ai_engine.agent.action_plan import ActionPlan, ActionResult


class EmailTool(BaseTool):
    """Task 1: Read, Classify, Draft, Archive Mail."""
    name = "email_tool"
    description = "Manage email: read, summarize, draft replies, and archive"
    task_number = 1
    requires_confirmation = True

    def plan(self, context: Dict[str, Any]) -> ActionPlan:
        subaction = context.get("subaction", "draft_reply")
        recipient = context.get("recipient", "Unknown")
        subject = context.get("subject", "No subject")
        draft_body = context.get("body", "")

        return ActionPlan(
            tool_name=self.name,
            task_number=self.task_number,
            summary=f"Send email to {recipient}: '{subject}'",
            details={
                "To": recipient,
                "Subject": subject,
                "Body": draft_body,
                "Action": subaction,
            },
            credential_tier_needed=1,
            is_reversible=False,
            estimated_duration="< 10 seconds",
        )

    def execute(self, context: Dict[str, Any], approved: bool) -> ActionResult:
        action_id = context.get("action_id", uuid4())
        if not approved:
            return ActionResult(
                action_id=action_id,
                success=False,
                message="Email draft cancelled by user. No message was sent.",
            )
        # Execute approved send
        recipient = context.get("recipient", "recipient")
        return ActionResult(
            action_id=action_id,
            success=True,
            message=f"Email successfully sent to {recipient}.",
            reference_number=f"MSG-{uuid4().hex[:8].upper()}",
            follow_up_suggested="Check back later for replies.",
        )


class CalendarTool(BaseTool):
    """Task 2: Manage Google Calendar events and reminders."""
    name = "calendar_tool"
    description = "Manage calendar: schedule appointments, set bill due date reminders"
    task_number = 2
    requires_confirmation = True

    def plan(self, context: Dict[str, Any]) -> ActionPlan:
        title = context.get("title", "New Event")
        date_str = context.get("date", "Upcoming")
        time_str = context.get("time", "10:00 AM")
        location = context.get("location", "Online")

        return ActionPlan(
            tool_name=self.name,
            task_number=self.task_number,
            summary=f"Schedule calendar event: '{title}' on {date_str} at {time_str}",
            details={
                "Title": title,
                "Date": date_str,
                "Time": time_str,
                "Location": location,
                "Reminders": "1 day before, 1 hour before",
            },
            credential_tier_needed=1,
            is_reversible=True,
            estimated_duration="< 5 seconds",
        )

    def execute(self, context: Dict[str, Any], approved: bool) -> ActionResult:
        action_id = context.get("action_id", uuid4())
        if not approved:
            return ActionResult(
                action_id=action_id,
                success=False,
                message="Calendar addition cancelled by user.",
            )
        title = context.get("title", "Event")
        return ActionResult(
            action_id=action_id,
            success=True,
            message=f"Event '{title}' successfully added to your calendar with reminders set.",
            reference_number=f"CAL-{uuid4().hex[:8].upper()}",
        )


class BillPaymentTool(BaseTool):
    """Task 3: Pay Bills (up to payment authentication gate; never handles Tier 3 credentials)."""
    name = "bill_payment_tool"
    description = "Pre-fill biller payment info and guide user to authentication gate"
    task_number = 3
    requires_confirmation = True
    credential_tier_needed = 1

    def plan(self, context: Dict[str, Any]) -> ActionPlan:
        biller = context.get("biller", "Utility Provider")
        account_ref = context.get("account_number", "Unknown")
        amount = context.get("amount", "0.00")
        currency = context.get("currency", "USD")

        return ActionPlan(
            tool_name=self.name,
            task_number=self.task_number,
            summary=f"Prepare payment of {currency} {amount} to {biller}",
            details={
                "Biller": biller,
                "Account Reference": account_ref,
                "Amount": f"{currency} {amount}",
                "Payment Portal": context.get("portal_url", "https://portal.payment.provider"),
            },
            credential_tier_needed=1,
            is_reversible=False,
            estimated_duration="1-2 minutes",
            requires_auth_gate=True,
            auth_gate_message=(
                "I will pre-fill your biller reference, name, and amount. "
                "Per security rule R2, I will pause at the payment authentication gate. "
                "You will enter your UPI PIN / Card CVV manually."
            ),
        )

    def execute(self, context: Dict[str, Any], approved: bool) -> ActionResult:
        action_id = context.get("action_id", uuid4())
        if not approved:
            return ActionResult(
                action_id=action_id,
                success=False,
                message="Bill payment preparation cancelled.",
            )
        biller = context.get("biller", "Provider")
        amount = context.get("amount", "0.00")
        return ActionResult(
            action_id=action_id,
            success=True,
            message=(
                f"Opened {biller} payment portal and pre-filled account details for amount {amount}. "
                "Waiting at authentication gate for your approval."
            ),
            reference_number=f"BILL-{uuid4().hex[:8].upper()}",
            follow_up_suggested="Let me know when payment is complete so I can record the confirmation.",
        )


class RefundTool(BaseTool):
    """Task 4: Chase Refunds (track status, draft follow-up chase emails)."""
    name = "refund_tool"
    description = "Track delayed refunds and draft chase emails to merchant support"
    task_number = 4
    requires_confirmation = True

    def plan(self, context: Dict[str, Any]) -> ActionPlan:
        merchant = context.get("merchant", "Merchant")
        order_ref = context.get("order_number", "Unknown")
        amount = context.get("amount", "0.00")

        return ActionPlan(
            tool_name=self.name,
            task_number=self.task_number,
            summary=f"Draft refund chase email to {merchant} for Order #{order_ref}",
            details={
                "Merchant": merchant,
                "Order Number": order_ref,
                "Refund Amount": amount,
                "Draft Subject": f"Follow-up: Refund for Order #{order_ref}",
                "Status": "OVERDUE",
            },
            credential_tier_needed=1,
            is_reversible=False,
        )

    def execute(self, context: Dict[str, Any], approved: bool) -> ActionResult:
        action_id = context.get("action_id", uuid4())
        if not approved:
            return ActionResult(
                action_id=action_id,
                success=False,
                message="Refund chase email cancelled.",
            )
        merchant = context.get("merchant", "Merchant")
        return ActionResult(
            action_id=action_id,
            success=True,
            message=f"Refund chase email sent to {merchant} support.",
            reference_number=f"RFD-{uuid4().hex[:8].upper()}",
            follow_up_suggested="I will monitor your inbox for updates from this merchant.",
        )


class BookingTool(BaseTool):
    """Task 5: Book Appointments & Reservations."""
    name = "booking_tool"
    description = "Book doctor, salon, restaurant, or hotel appointments"
    task_number = 5
    requires_confirmation = True

    def plan(self, context: Dict[str, Any]) -> ActionPlan:
        venue = context.get("venue", "Service Provider")
        booking_type = context.get("booking_type", "Appointment")
        date_str = context.get("date", "Date TBD")
        time_str = context.get("time", "Time TBD")

        return ActionPlan(
            tool_name=self.name,
            task_number=self.task_number,
            summary=f"Book {booking_type} at {venue} on {date_str} at {time_str}",
            details={
                "Venue": venue,
                "Service": booking_type,
                "Date": date_str,
                "Time": time_str,
                "Party Size": context.get("party_size", 1),
                "Customer Name": context.get("user_name", "Valued Client"),
            },
            credential_tier_needed=1,
        )

    def execute(self, context: Dict[str, Any], approved: bool) -> ActionResult:
        action_id = context.get("action_id", uuid4())
        if not approved:
            return ActionResult(
                action_id=action_id,
                success=False,
                message="Booking cancelled.",
            )
        venue = context.get("venue", "Venue")
        return ActionResult(
            action_id=action_id,
            success=True,
            message=f"Booking confirmed at {venue}.",
            reference_number=f"BKG-{uuid4().hex[:8].upper()}",
            follow_up_suggested="Would you like me to add this reservation to your Google Calendar?",
        )


class FormFillTool(BaseTool):
    """Task 6: Fill Forms (pull from Vault Tier 1/2 and document history)."""
    name = "form_fill_tool"
    description = "Draft and complete official, insurance, or service forms"
    task_number = 6
    requires_confirmation = True
    credential_tier_needed = 2

    def plan(self, context: Dict[str, Any]) -> ActionPlan:
        form_name = context.get("form_name", "Official Form")
        fields_preview = context.get("fields", {})

        return ActionPlan(
            tool_name=self.name,
            task_number=self.task_number,
            summary=f"Draft form submission: '{form_name}'",
            details={
                "Form Name": form_name,
                "Fields Filled": fields_preview,
                "Tier 2 Data Included": context.get("tier2_fields", []),
            },
            credential_tier_needed=2,
        )

    def execute(self, context: Dict[str, Any], approved: bool) -> ActionResult:
        action_id = context.get("action_id", uuid4())
        if not approved:
            return ActionResult(
                action_id=action_id,
                success=False,
                message="Form submission draft cancelled.",
            )
        form_name = context.get("form_name", "Form")
        return ActionResult(
            action_id=action_id,
            success=True,
            message=f"Form '{form_name}' submitted successfully.",
            reference_number=f"SUB-{uuid4().hex[:8].upper()}",
        )
