import { sendChatPrompt, confirmAction } from "../services/api.js";

/* ---------- Elements ---------- */
const app      = document.getElementById("app");
const messages = document.getElementById("messages");
const composer = document.getElementById("composer");
const input    = document.getElementById("input");
const vamp     = document.getElementById("vamp");
const tilt     = document.getElementById("tilt");

const SESSION_ID = "web-" + Math.random().toString(36).slice(2, 10);

/* ---------- Vampire: flap on press ---------- */
function flap() {
  vamp.classList.remove("flapping");
  void vamp.offsetWidth;
  vamp.classList.add("flapping");
}
vamp.addEventListener("animationend", (e) => {
  if (e.target === vamp) vamp.classList.remove("flapping");
});
vamp.addEventListener("pointerdown", flap);
vamp.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flap(); }
});

/* 3D tilt that follows the pointer */
window.addEventListener("pointermove", (e) => {
  const r = tilt.getBoundingClientRect();
  const dx = (e.clientX - (r.left + r.width / 2)) / window.innerWidth;
  const dy = (e.clientY - (r.top + r.height / 2)) / window.innerHeight;
  tilt.style.setProperty("--ry", (dx * 28).toFixed(1) + "deg");
  tilt.style.setProperty("--rx", (-dy * 20).toFixed(1) + "deg");
});
window.addEventListener("pointerleave", () => {
  tilt.style.setProperty("--ry", "0deg");
  tilt.style.setProperty("--rx", "0deg");
});

/* ---------- Chat UI ---------- */
function renderMarkdownSafe(text) {
  if (window.marked && window.DOMPurify) {
    window.marked.setOptions({ breaks: true, gfm: true });
    return window.DOMPurify.sanitize(window.marked.parse(text));
  }
  return null;
}

function addMessage(text, kind, source = null, action = null) {
  const el = document.createElement("div");
  el.className = "msg " + kind;

  const body = document.createElement("div");
  body.className = "msg-text";
  if (kind === "ai") {
    const html = renderMarkdownSafe(text);
    if (html !== null) {
      body.innerHTML = html;
    } else {
      body.textContent = text;
    }
  } else {
    body.textContent = text;
  }
  el.appendChild(body);

  if (source) {
    const srcEl = document.createElement("div");
    srcEl.className = "msg-source";
    srcEl.textContent = `Source: ${source}`;
    el.appendChild(srcEl);
  }

  if (action && action.action_id) {
    const card = document.createElement("div");
    card.className = "action-card";

    const title = document.createElement("div");
    title.className = "action-title";
    title.textContent = action.title || "Pending Action";
    card.appendChild(title);

    if (action.auth_note) {
      const note = document.createElement("div");
      note.className = "action-note";
      note.textContent = action.auth_note;
      card.appendChild(note);
    }

    const btnRow = document.createElement("div");
    btnRow.className = "action-buttons";

    const approveBtn = document.createElement("button");
    approveBtn.type = "button";
    approveBtn.className = "btn-approve";
    approveBtn.textContent = "Confirm";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn-cancel";
    cancelBtn.textContent = "Cancel";

    const handleDecision = async (approved) => {
      approveBtn.disabled = true;
      cancelBtn.disabled = true;
      try {
        const res = await confirmAction(action.action_id, approved);
        const statusText = res.reference_number
          ? `${res.message} (Ref: ${res.reference_number})`
          : res.message;
        addMessage(statusText, "ai");
      } catch (err) {
        addMessage(`Could not process action: ${err.message}`, "ai");
      }
    };

    approveBtn.addEventListener("click", () => handleDecision(true));
    cancelBtn.addEventListener("click", () => handleDecision(false));

    btnRow.appendChild(approveBtn);
    btnRow.appendChild(cancelBtn);
    card.appendChild(btnRow);
    el.appendChild(card);
  }

  messages.appendChild(el);
  messages.scrollTop = messages.scrollHeight;
  return el;
}

function autoGrow() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 140) + "px";
}

async function send() {
  const text = input.value.trim();
  if (!text) return;

  app.classList.add("chatting");
  addMessage(text, "user");
  input.value = "";
  autoGrow();

  const thinkingEl = addMessage("Thinking...", "ai");
  flap();

  try {
    const data = await sendChatPrompt(text, SESSION_ID);
    thinkingEl.remove();
    addMessage(data.reply || "No response received.", "ai", data.source, data.action);
  } catch (err) {
    thinkingEl.remove();
    addMessage(`Error reaching LifeDesk AI backend: ${err.message}`, "ai");
  }
}

composer.addEventListener("submit", (e) => { e.preventDefault(); send(); });
input.addEventListener("input", autoGrow);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    send();
  }
});

input.focus();
