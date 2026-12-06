from typing import List, Dict, Any


class ConversationMemory:
    """Sliding window conversation history: keeps up to 10 turns.
    Summarizes older turns to stay strictly within Qwen 8k context window.
    """

    def __init__(self, max_turns: int = 10):
        self.max_turns = max_turns
        self.turns: List[Dict[str, str]] = []  # [{"role": "user"|"assistant", "content": "..."}]
        self.summary_note: str = ""

    def add_turn(self, role: str, content: str):
        self.turns.append({"role": role, "content": content})
        if len(self.turns) > self.max_turns * 2:
            # Summarize earliest 5 turns
            trimmed = self.turns[:10]
            self.turns = self.turns[10:]
            earlier_text = " ".join([f"{t['role']}: {t['content'][:100]}" for t in trimmed])
            self.summary_note = (self.summary_note + f" [Earlier context: {earlier_text}]")[:1000]

    def get_messages(self, system_prompt: str) -> List[Dict[str, str]]:
        msgs = [{"role": "system", "content": system_prompt}]
        if self.summary_note:
            msgs.append({"role": "system", "content": f"Prior Conversation Summary: {self.summary_note}"})
        msgs.extend(self.turns)
        return msgs
