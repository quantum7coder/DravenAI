const API_BASE = "http://127.0.0.1:8000/api/v1";

/**
 * Send a single-prompt message to the LifeDesk AI Agent.
 * @param {string} prompt
 * @param {string} sessionId
 * @returns {Promise<{reply: string, action: object|null, source: string|null}>}
 */
export async function sendChatPrompt(prompt, sessionId = "web-session-1") {
  const res = await fetch(`${API_BASE}/agent/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, session_id: sessionId }),
  });

  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`Backend error (${res.status}): ${errText}`);
  }
  return res.json();
}

/**
 * Confirm or cancel a proposed ActionPlan.
 * @param {string} actionId
 * @param {boolean} approved
 */
export async function confirmAction(actionId, approved) {
  const res = await fetch(`${API_BASE}/agent/confirm-action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action_id: actionId, approved }),
  });

  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`Action confirmation error (${res.status}): ${errText}`);
  }
  return res.json();
}
