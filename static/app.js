const messagesEl = document.getElementById("messages");
const form = document.getElementById("chat-form");
const input = document.getElementById("user-input");

/**
 * Backend: `python main.py` → http://127.0.0.1:8765
 * The meta tag defaults to that URL so Live Server, file://, and the app server all call the same API.
 */
const DEFAULT_API_BASE = "http://127.0.0.1:8765";

function getApiBase() {
  const meta = document.querySelector('meta[name="chatbot-api-base"]')?.getAttribute("content");
  if (meta != null && String(meta).trim() !== "") {
    return String(meta).trim().replace(/\/$/, "");
  }
  const { protocol, port } = window.location;
  if (protocol === "file:") {
    return DEFAULT_API_BASE;
  }
  // Page served by python main.py on the same port: use relative /api/... (same origin for localhost OR 127.0.0.1)
  if (port === "8765") {
    return "";
  }
  return DEFAULT_API_BASE;
}

function apiUrl(path) {
  const base = getApiBase();
  const p = path.startsWith("/") ? path : `/${path}`;
  return base ? `${base}${p}` : p;
}

/** Last turns for Groq context (user/assistant alternating). */
const chatHistory = [];
const MAX_HISTORY_TURNS = 12;

function escapeHtml(s) {
  const div = document.createElement("div");
  div.textContent = s;
  return div.innerHTML;
}

/** Minimal markdown: ### headings, **bold**, - bullets, --- hr, line breaks */
function renderMarkdown(md) {
  const lines = md.split("\n");
  const out = [];
  let inUl = false;

  const flushUl = () => {
    if (inUl) {
      out.push("</ul>");
      inUl = false;
    }
  };

  for (const line of lines) {
    const t = line.trim();
    if (t === "---") {
      flushUl();
      out.push("<hr />");
      continue;
    }
    if (t.startsWith("### ")) {
      flushUl();
      out.push(`<h3>${inlineMd(t.slice(4))}</h3>`);
      continue;
    }
    if (t.startsWith("- ")) {
      if (!inUl) {
        out.push("<ul>");
        inUl = true;
      }
      out.push(`<li>${inlineMd(t.slice(2))}</li>`);
      continue;
    }
    if (t === "") {
      flushUl();
      continue;
    }
    flushUl();
    out.push(`<p>${inlineMd(line)}</p>`);
  }
  flushUl();
  return out.join("");
}

function inlineMd(text) {
  let s = escapeHtml(text);
  s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/\*(.+?)\*/g, "<em>$1</em>");
  return s;
}

function addMessage(role, html, meta) {
  const wrap = document.createElement("div");
  wrap.className = `msg ${role}`;
  if (role === "bot" && meta) {
    const metaEl = document.createElement("div");
    metaEl.className = "meta";
    metaEl.textContent = meta;
    wrap.appendChild(metaEl);
  }
  const body = document.createElement("div");
  body.className = "body";
  body.innerHTML = html;
  wrap.appendChild(body);
  messagesEl.appendChild(wrap);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return wrap;
}

function explainHttpError(status) {
  if (status === 404) {
    return (
      "API returned 404. Start the backend: open a terminal in the chatbot folder and run `python main.py`. " +
      "Then open http://127.0.0.1:8765 in your browser (do not rely on a static server for the API). " +
      "If the API uses another port, set chatbot-api-base in index.html to match PORT in main.py."
    );
  }
  return `HTTP ${status}`;
}

async function readErrorDetail(res) {
  const j = await res.json().catch(() => ({}));
  const parts = [];
  if (j.error) parts.push(String(j.error));
  if (j.path) parts.push(`path: ${j.path}`);
  if (j.hint) parts.push(j.hint);
  if (parts.length) return parts.join(" — ");
  return explainHttpError(res.status);
}

async function fetchJsonChat(trimmed) {
  const res = await fetch(apiUrl("/api/chat"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: trimmed, history: chatHistory }),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res));
  }
  return res.json();
}

async function fetchStreamChat(trimmed) {
  const res = await fetch(apiUrl("/api/chat/stream"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: trimmed, history: chatHistory }),
  });
  if (res.status === 503) return { fallback: true, res: null };
  if (!res.ok) {
    throw new Error(await readErrorDetail(res));
  }
  return { fallback: false, res };
}

async function checkBackend() {
  const banner = document.getElementById("api-banner");
  if (!banner) return;
  const base = getApiBase() || window.location.origin;
  try {
    const r = await fetch(apiUrl("/api/health"));
    if (!r.ok) throw new Error();
    const data = await r.json();
    if (data.service !== "college-chatbot") {
      banner.classList.remove("hidden");
      banner.textContent =
        "Wrong server on this URL: GET /api/health must report service=college-chatbot. " +
        "Another app may be using the API port — stop it, or change PORT in main.py and chatbot-api-base in index.html.";
      return;
    }
    banner.classList.add("hidden");
    banner.textContent = "";
  } catch {
    banner.classList.remove("hidden");
    banner.textContent =
      "Backend not reachable at " +
      base +
      "/api/health. In a terminal: cd to the chatbot folder and run `python main.py`, then refresh. " +
      "If the port is busy, edit PORT in main.py and set chatbot-api-base to match.";
  }
}

checkBackend();

async function readSseTokens(res, onAccumulated) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let fullText = "";
  let meta = { audience: "", topics: [] };

  const handleLine = (line) => {
    if (!line.startsWith("data: ")) return;
    let obj;
    try {
      obj = JSON.parse(line.slice(6));
    } catch {
      return;
    }
    if (obj.type === "token" && obj.text) {
      fullText += obj.text;
      onAccumulated?.(fullText);
    } else if (obj.type === "done") {
      meta = { audience: obj.audience || "", topics: obj.topics || [] };
    } else if (obj.type === "error") {
      throw new Error(obj.message || "Stream error");
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep;
    while ((sep = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      for (const line of block.split("\n")) {
        handleLine(line);
      }
    }
  }
  if (buffer.trim()) {
    for (const line of buffer.split("\n")) {
      handleLine(line);
    }
  }
  return { fullText, meta };
}

function pushHistory(userText, assistantText) {
  chatHistory.push({ role: "user", content: userText });
  chatHistory.push({ role: "assistant", content: assistantText });
  while (chatHistory.length > MAX_HISTORY_TURNS * 2) {
    chatHistory.shift();
    chatHistory.shift();
  }
}

async function sendMessage(text) {
  const trimmed = text.trim();
  if (!trimmed) return;

  addMessage("user", `<p>${escapeHtml(trimmed)}</p>`);

  const typing = document.createElement("div");
  typing.className = "msg bot typing";
  typing.textContent = "…";
  messagesEl.appendChild(typing);
  messagesEl.scrollTop = messagesEl.scrollHeight;

  const sendBtn = form.querySelector(".send-btn");
  sendBtn.disabled = true;

  try {
    const streamResult = await fetchStreamChat(trimmed);
    typing.remove();

    if (streamResult.fallback) {
      const data = await fetchJsonChat(trimmed);
      const meta = `Audience: ${data.audience} · Topics: ${data.topics.join(", ")}`;
      addMessage("bot", renderMarkdown(data.reply), meta);
      pushHistory(trimmed, data.reply);
      return;
    }

    const botWrap = addMessage("bot", `<div class="stream-plain"></div>`, "Streaming…");
    const streamEl = botWrap.querySelector(".stream-plain");
    const metaEl = botWrap.querySelector(".meta");

    const { fullText, meta } = await readSseTokens(streamResult.res, (acc) => {
      if (streamEl) {
        streamEl.textContent = acc;
        messagesEl.scrollTop = messagesEl.scrollHeight;
      }
    });

    if (metaEl) {
      metaEl.textContent = `Audience: ${meta.audience} · Topics: ${meta.topics.join(", ")}`;
    }
    const bodyDiv = streamEl?.parentElement;
    if (bodyDiv) bodyDiv.innerHTML = renderMarkdown(fullText);

    pushHistory(trimmed, fullText);
  } catch (e) {
    typing.remove();
    addMessage(
      "bot",
      `<p><strong>Something went wrong.</strong> ${escapeHtml(String(e.message))}</p>`,
      "Error"
    );
  } finally {
    sendBtn.disabled = false;
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value;
  input.value = "";
  sendMessage(text);
});

document.querySelectorAll(".prompt-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const msg = btn.getAttribute("data-msg");
    if (msg) sendMessage(msg);
  });
});

input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    form.requestSubmit();
  }
});
