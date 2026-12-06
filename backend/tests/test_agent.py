import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_agent_chat_email_inbox_query(client: AsyncClient, db_session: AsyncSession):
    # Test reading inbox via single prompt
    payload = {
        "prompt": "Check my inbox and tell me what emails I have",
    }
    res = await client.post("/api/v1/agent/chat", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert "reply" in data
    # Should mention found emails or sender/subject
    assert any(k in data["reply"].lower() for k in ["email", "inbox", "torrent", "appointment", "refund", "zara"])



@pytest.mark.asyncio
async def test_agent_chat_action_proposal_and_confirm(client: AsyncClient, db_session: AsyncSession):
    # Single clean prompt format requesting action
    chat_payload = {
        "prompt": "Please pay my electricity bill",
    }
    res = await client.post("/api/v1/agent/chat", json=chat_payload)
    assert res.status_code == 200
    data = res.json()
    assert "reply" in data
    assert data["action"] is not None
    action_id = data["action"]["action_id"]

    # Confirm action
    confirm_payload = {
        "action_id": action_id,
        "approved": True,
    }
    confirm_res = await client.post("/api/v1/agent/confirm-action", json=confirm_payload)
    assert confirm_res.status_code == 200
    res_data = confirm_res.json()
    assert res_data["success"] is True
    assert "reference_number" in res_data
