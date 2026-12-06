from abc import ABC, abstractmethod
from typing import Dict, Any
from ai_engine.agent.action_plan import ActionPlan, ActionResult


class BaseTool(ABC):
    name: str
    description: str
    task_number: int  # 1 to 6
    requires_confirmation: bool = True
    credential_tier_needed: int = 1

    @abstractmethod
    def plan(self, context: Dict[str, Any]) -> ActionPlan:
        """Build and return ActionPlan before execution. No external side effects."""
        pass

    @abstractmethod
    def execute(self, context: Dict[str, Any], approved: bool) -> ActionResult:
        """Execute only if approved=True. Never perform real actions if approved=False."""
        pass
