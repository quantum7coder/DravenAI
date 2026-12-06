from typing import Any, Dict, List, Optional
from uuid import UUID

from ai_engine.agent.action_plan import ActionResult
from ai_engine.agent.orchestrator import orchestrator


class AgentCore:
    """Facade over AgentOrchestrator for backward compatibility."""

    def chat(
        self,
        user_id: UUID,
        message: str,
        session_id: str = "default_session",
        citations: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        return orchestrator.run(
            user_id=user_id,
            message=message,
            session_id=session_id,
            citations=citations,
        )

    def confirm_action(self, action_id: UUID, approved: bool) -> ActionResult:
        return orchestrator.confirm_action(action_id=action_id, approved=approved)

    def get_pending_actions(self) -> List[Dict[str, Any]]:
        return orchestrator.get_pending_actions()


agent_core = AgentCore()
