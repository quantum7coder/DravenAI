from typing import Dict, Type
from ai_engine.agent.tools.base_tool import BaseTool
from ai_engine.agent.tools.task_tools import (
    EmailTool,
    CalendarTool,
    BillPaymentTool,
    RefundTool,
    BookingTool,
    FormFillTool,
)


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, BaseTool] = {
            "email_tool": EmailTool(),
            "calendar_tool": CalendarTool(),
            "bill_payment_tool": BillPaymentTool(),
            "refund_tool": RefundTool(),
            "booking_tool": BookingTool(),
            "form_fill_tool": FormFillTool(),
        }
        self._intent_map: Dict[str, BaseTool] = {
            "read_mail": self._tools["email_tool"],
            "calendar": self._tools["calendar_tool"],
            "pay_bill": self._tools["bill_payment_tool"],
            "chase_refund": self._tools["refund_tool"],
            "book": self._tools["booking_tool"],
            "fill_form": self._tools["form_fill_tool"],
        }

    def get_tool(self, tool_name: str) -> BaseTool | None:
        return self._tools.get(tool_name)

    def get_tool_for_intent(self, intent: str) -> BaseTool | None:
        return self._intent_map.get(intent)


tool_registry = ToolRegistry()
