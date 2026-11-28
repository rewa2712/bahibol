const feed = document.getElementById("feed");
const ledgerEl = document.getElementById("ledger");
const dueTotal = document.getElementById("due-total");
const banner = document.getElementById("banner");
const samplesEl = document.getElementById("samples");
const mic = document.getElementById("mic");
const micHint = document.getElementById("mic-hint");
const muteBtn = document.getElementById("mute");
const typed = document.getElementById("typed");
const toast = document.getElementById("toast");
const chatScreen = document.getElementById("screen-chat");
const ledgerScreen = document.getElementById("screen-ledger");

const state = {
  gemini: false,
  muted: localStorage.getItem("bahibol-mute") === "1",
  lastSpokenId: 0,
  recording: false,
  customers: [],
};

muteBtn.setAttribute("aria-pressed", state.muted ? "true" : "false");
muteBtn.textContent = state.muted ? "Awaaz off" : "Awaaz on";

function rupees(amount) {
  const sign = amount < 0 ? "-" : "";
  const digits = String(Math.abs(Math.round(amount)));
  if (digits.length <= 3) return sign + digits;
  const last3 = digits.slice(-3);
  let head = digits.slice(0, -3);
  const groups = [];
  while (head.length > 2) {
    groups.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head) groups.unshift(head);
  return sign + groups.join(",") + "," + last3;
}

function showToast(text) {
  toast.hidden = false;
  toast.textContent = text;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    toast.hidden = true;
  }, 3200);
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail || "Server ne jawab nahi diya.";
    throw new Error(typeof detail === "string" ? detail : "Request fail ho gayi.");
  }
  return data;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function renderMessages(messages) {
  feed.replaceChildren();
  if (!messages.length) {
    feed.appendChild(el("p", "empty", "Abhi koi baat nahi. Mic dabaiye ya neeche likhiye."));
    return;
  }
  for (const message of messages) {
    const bubble = el("article", `bubble ${message.role}`);
    bubble.appendChild(el("p", "", message.text));
    const understood = message.payload && message.payload.understood;
    if (understood) bubble.appendChild(el("p", "meta", understood));
    if (message.kind === "reminder" && message.payload && message.payload.reminder_id && message.payload.message) {
      bubble.appendChild(renderReminder(message.payload));
    }
    feed.appendChild(bubble);
  }
  feed.scrollTop = feed.scrollHeight;
}

function renderReminder(payload) {
  const card = el("div", "reminder");
  card.appendChild(el("p", "", payload.message));
  if (payload.status === "draft") {
    const actions = el("div", "reminder-actions");
    const send = el("button", "go", "Bhejo");
    send.type = "button";
    send.dataset.action = "send";
    send.dataset.id = String(payload.reminder_id);
    const cancel = el("button", "stop", "Roko");
    cancel.type = "button";
    cancel.dataset.action = "cancel";
    cancel.dataset.id = String(payload.reminder_id);
    actions.append(send, cancel);
    card.appendChild(actions);
  } else if (payload.status === "sent") {
    card.appendChild(el("span", "badge", "Bhej diya"));
  } else {
    card.appendChild(el("span", "badge off", "Rok diya"));
  }
  return card;
}

function renderLedger() {
  ledgerEl.replaceChildren();
  if (!state.customers.length) {
    ledgerEl.appendChild(el("p", "empty", "Koi khata nahi. Pehle udhaar boliye."));
    return;
  }
  for (const customer of state.customers) {
    const card = el("article", "person");
    card.dataset.id = String(customer.id);
    const button = document.createElement("button");
    button.type = "button";
    const label = el("span", "");
    label.appendChild(el("span", "name", customer.name));
    const count = customer.entry_count || 0;
    label.appendChild(el("span", "sub", count + " entry"));
    const balance = el(
      "span",
      "balance" + (customer.balance < 0 ? " advance" : customer.balance === 0 ? " zero" : ""),
      customer.balance < 0 ? rupees(Math.abs(customer.balance)) + " advance" : "₹" + rupees(customer.balance)
    );
    button.append(label, balance);
    button.addEventListener("click", () => toggleCustomer(card, customer.id));
    const entries = el("div", "entries");
    card.append(button, entries);
    ledgerEl.appendChild(card);
  }
}

async function toggleCustomer(card, id) {
  const open = card.classList.toggle("open");
  const box = card.querySelector(".entries");
  if (!open) return;
  box.replaceChildren(el("p", "meta", "La rahe hain..."));
  try {
    const data = await api("/api/customers/" + id);
    box.replaceChildren();
    if (!data.entries.length) {
      box.appendChild(el("p", "meta", "Koi entry nahi."));
      return;
    }
    for (const entry of data.entries) {
      const row = el("div", "entry" + (entry.undone ? " undone" : ""));
      const left = el("div", "");
      const kind = entry.type === "credit" ? "Udhaar" : "Jama";
      left.appendChild(el("div", "kind " + entry.type, entry.undone ? kind + " · hata diya" : kind));
      const goods = (entry.items || [])
        .map((item) => {
          const qty = Number.isInteger(item.qty) ? String(item.qty) : String(item.qty);
          return (item.unit ? qty + " " + item.unit + " " : qty + " ") + item.name;
        })
        .join(", ");
      if (goods) left.appendChild(el("div", "meta", goods));
      left.appendChild(el("div", "meta", (entry.created_on || "").split("T")[0]));
      row.append(left, el("strong", "", "₹" + rupees(entry.amount)));
      box.appendChild(row);
    }
  } catch (error) {
    box.replaceChildren(el("p", "meta", error.message));
  }
}

async function refresh(speakNew) {
  const [status, messages, book] = await Promise.all([
    api("/api/status"),
    api("/api/messages"),
    api("/api/customers"),
  ]);
  state.gemini = Boolean(status.gemini);
  state.customers = book.customers || [];
  banner.hidden = !status.demo_mode;
  dueTotal.textContent = "₹" + rupees(status.total_due || 0);
  renderMessages(messages.messages || []);
  renderLedger();
  if (speakNew) speakLatest(messages.messages || []);
}

function speakLatest(messages) {
  const last = [...messages].reverse().find((row) => row.role === "assistant");
  if (!last || last.id === state.lastSpokenId) return;
  state.lastSpokenId = last.id;
  speak(last.speak_text || last.text);
}

async function speak(text) {
  if (state.muted || !text) return;
  try {
    const response = await fetch("/api/tts?text=" + encodeURIComponent(text));
    if (response.ok) {
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
      return;
    }
  } catch (_error) {
    /* browser voice below */
  }
  if (!("speechSynthesis" in window)) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "hi-IN";
  utterance.rate = 0.95;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
}

async function sendText(text) {
  const clean = text.trim();
  if (!clean) return;
  typed.disabled = true;
  try {
    await api("/api/turn", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text: clean}),
    });
    typed.value = "";
    await refresh(true);
  } catch (error) {
    showToast(error.message);
  } finally {
    typed.disabled = false;
    typed.focus();
  }
}

async function sendAudio(blob) {
  const body = new FormData();
  body.append("file", blob, "bahibol.webm");
  try {
    await api("/api/turn/audio", {method: "POST", body});
    await refresh(true);
  } catch (error) {
    showToast(error.message);
  }
}

async function loadSamples() {
  const data = await api("/api/samples");
  samplesEl.replaceChildren();
  for (const sample of data.samples) {
    const button = el("button", "", sample.label);
    button.type = "button";
    button.title = sample.text;
    button.addEventListener("click", () => sendText(sample.text));
    samplesEl.appendChild(button);
  }
}

document.getElementById("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  sendText(typed.value);
});

document.getElementById("undo-btn").addEventListener("click", () => {
  sendText("last wala hata do");
});

document.getElementById("reset-demo").addEventListener("click", async () => {
  await api("/api/demo/reset", {method: "POST"});
  state.lastSpokenId = 0;
  await refresh(false);
  showToast("Demo khata wapas aa gaya.");
});

muteBtn.addEventListener("click", () => {
  state.muted = !state.muted;
  localStorage.setItem("bahibol-mute", state.muted ? "1" : "0");
  muteBtn.setAttribute("aria-pressed", state.muted ? "true" : "false");
  muteBtn.textContent = state.muted ? "Awaaz off" : "Awaaz on";
  if (state.muted && "speechSynthesis" in window) window.speechSynthesis.cancel();
});

for (const tab of document.querySelectorAll(".tab")) {
  tab.addEventListener("click", () => {
    const screen = tab.dataset.screen;
    document.querySelectorAll(".tab").forEach((node) => node.classList.toggle("active", node === tab));
    chatScreen.hidden = screen !== "chat";
    ledgerScreen.hidden = screen !== "ledger";
    if (screen === "ledger") refresh(false);
  });
}

feed.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const id = button.dataset.id;
  const action = button.dataset.action;
  button.disabled = true;
  try {
    if (action === "send") {
      const card = button.closest(".reminder");
      const message = card ? card.querySelector("p").textContent : "";
      try {
        await navigator.clipboard.writeText(message);
      } catch (_error) {
        /* clipboard is optional; the ledger still marks it sent */
      }
      await api("/api/reminders/" + id + "/send", {method: "POST"});
      showToast("Yaad sent mark ho gayi. Message copy bhi ho gaya, agar clipboard mili.");
    } else {
      await api("/api/reminders/" + id + "/cancel", {method: "POST"});
    }
    await refresh(true);
  } catch (error) {
    showToast(error.message);
    button.disabled = false;
  }
});

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recorder = null;
let stream = null;
let chunks = [];
let recognition = null;
let heard = "";
let holdTimer = 0;
let holdGeneration = 0;

function stopTracks() {
  if (stream) stream.getTracks().forEach((track) => track.stop());
  stream = null;
}

async function startHold(event) {
  event.preventDefault();
  if (state.recording) return;
  const generation = ++holdGeneration;
  state.recording = true;
  heard = "";
  mic.classList.add("recording");
  mic.setAttribute("aria-pressed", "true");
  micHint.textContent = "Sun rahe hain...";
  holdTimer = Date.now();
  try {
    mic.setPointerCapture(event.pointerId);
  } catch (_error) {
    /* pointer capture is a convenience, not required */
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio: true});
  } catch (_error) {
    if (generation !== holdGeneration) return;
    state.recording = false;
    mic.classList.remove("recording");
    mic.setAttribute("aria-pressed", "false");
    micHint.textContent = "Daba kar boliye";
    showToast("Mic ki ijazat nahi mili. Neeche likh kar bhejein.");
    return;
  }
  if (!state.recording || generation !== holdGeneration) {
    stopTracks();
    return;
  }
  chunks = [];
  const mime = window.MediaRecorder && MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
    ? "audio/webm;codecs=opus"
    : "";
  recorder = new MediaRecorder(stream, mime ? {mimeType: mime} : undefined);
  recorder.addEventListener("dataavailable", (chunk) => {
    if (chunk.data && chunk.data.size) chunks.push(chunk.data);
  });
  recorder.start();
  if (!state.gemini && SpeechRecognition) {
    recognition = new SpeechRecognition();
    recognition.lang = "hi-IN";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.onresult = (result) => {
      heard = Array.from(result.results).map((row) => row[0].transcript).join(" ");
    };
    try { recognition.start(); } catch (_error) { recognition = null; }
  }
}

function blobFromRecorder() {
  return new Promise((resolve) => {
    if (!recorder || recorder.state === "inactive") {
      resolve(new Blob(chunks, {type: "audio/webm"}));
      return;
    }
    recorder.addEventListener("stop", () => {
      resolve(new Blob(chunks, {type: recorder.mimeType || "audio/webm"}));
    }, {once: true});
    recorder.stop();
  });
}

async function endHold() {
  if (!state.recording) return;
  state.recording = false;
  mic.classList.remove("recording");
  mic.setAttribute("aria-pressed", "false");
  micHint.textContent = "Daba kar boliye";
  const elapsed = Date.now() - holdTimer;
  if (recognition) {
    try { recognition.stop(); } catch (_error) { /* already stopped */ }
  }
  const blob = await blobFromRecorder();
  stopTracks();
  if (elapsed < 350) {
    showToast("Mic ko daba kar rakho, phir boliye.");
    return;
  }
  if (state.gemini) {
    await sendAudio(blob);
    return;
  }
  await new Promise((resolve) => setTimeout(resolve, 250));
  if (heard.trim()) {
    await sendText(heard.trim());
    return;
  }
  showToast("Transcript nahi mila. Likh kar bhejein, ya upar sample phrase dabayein.");
}

mic.addEventListener("pointerdown", startHold);
mic.addEventListener("pointerup", endHold);
mic.addEventListener("pointercancel", endHold);
mic.addEventListener("contextmenu", (event) => event.preventDefault());

async function boot() {
  try {
    await loadSamples();
    await refresh(false);
    const messages = await api("/api/messages");
    const last = [...(messages.messages || [])].reverse().find((row) => row.role === "assistant");
    if (last) state.lastSpokenId = last.id;
  } catch (error) {
    showToast(error.message || "App shuru nahi ho paya.");
  }
}

boot();
