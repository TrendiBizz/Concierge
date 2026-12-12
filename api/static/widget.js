/*
 * Website AI Concierge - embeddable chat + Gemini Live voice widget.
 *
 * Install on a client's site with one line:
 *   <script src="https://api.example.com/widget.js" data-key="pk_..." defer></script>
 *
 * Optional attribute: data-autoopen="1" opens the panel on load (used by /demo pages).
 */
(function () {
  "use strict";

  var script = document.currentScript;
  if (!script || window.__ccWidgetLoaded) return;
  window.__ccWidgetLoaded = true;

  var KEY = script.getAttribute("data-key");
  if (!KEY) return;
  var API = new URL(script.src, location.href).origin;
  var SCRIPT_NONCE = script.nonce;
  var AUTOOPEN = script.getAttribute("data-autoopen") === "1";
  // Proactive nudge (opt-in, set by the host page): data-nudge-seconds="30" shows a small prompt above
  // the launcher after that many seconds; data-nudge-paths="/pricing,/quote" limits it to those path
  // prefixes (omit for every page); data-nudge-text overrides the wording. Shown once per browser session.
  var NUDGE_SECONDS = Math.max(0, Math.min(600, parseInt(script.getAttribute("data-nudge-seconds") || "0", 10) || 0));
  var NUDGE_PATHS = (script.getAttribute("data-nudge-paths") || "").split(",")
    .map(function (p) { return p.trim(); }).filter(Boolean);
  var NUDGE_TEXT = (script.getAttribute("data-nudge-text") || "").slice(0, 140);
  // H4 opt-in pre-chat form & H9 widget UI i18n (data-prechat="true", data-lang="en|mi|fr|es|de|zh")
  var PRECHAT_ENABLED = script.getAttribute("data-prechat") === "true" || script.getAttribute("data-prechat") === "1";
  var WIDGET_LANG = (script.getAttribute("data-lang") || "en").slice(0, 5).toLowerCase();
  var WIDGET_I18N = {
    en: { placeholder: "Ask a question…", send: "Send", prechatTitle: "Before we start", nameLabel: "Your name", contactLabel: "Email or phone", startChat: "Start chat" },
    mi: { placeholder: "Pātai mai…", send: "Tukua", prechatTitle: "I mua i te tīmatanga", nameLabel: "Tō ingoa", contactLabel: "Īmēra, waea rānei", startChat: "Tīmata kōrero" },
    fr: { placeholder: "Posez une question…", send: "Envoyer", prechatTitle: "Avant de commencer", nameLabel: "Votre nom", contactLabel: "E-mail ou téléphone", startChat: "Démarrer" },
    es: { placeholder: "Haz una pregunta…", send: "Enviar", prechatTitle: "Antes de empezar", nameLabel: "Tu nombre", contactLabel: "Correo o teléfono", startChat: "Iniciar chat" },
    de: { placeholder: "Stellen Sie eine Frage…", send: "Senden", prechatTitle: "Bevor wir starten", nameLabel: "Ihr Name", contactLabel: "E-Mail oder Telefon", startChat: "Chat starten" },
    zh: { placeholder: "请输入您的问题…", send: "发送", prechatTitle: "开始之前", nameLabel: "您的姓名", contactLabel: "邮箱或电话", startChat: "开始对话" }
  };
  var T = WIDGET_I18N[WIDGET_LANG] || WIDGET_I18N[WIDGET_LANG.split("-")[0]] || WIDGET_I18N.en;
  if (typeof window !== "undefined") window.__ccWidgetI18n = { lang: WIDGET_LANG, prechat: PRECHAT_ENABLED, strings: T };
  function nudgeAppliesToPath(path) {
    if (!NUDGE_PATHS.length) return true;
    return NUDGE_PATHS.some(function (p) { var base = p.replace(/\/+$/, "") || "/"; return path === base || path.indexOf(base + "/") === 0; });
  }

  // ------------------------------------------------------------ utilities
  function newSessionId() {
    var bytes = new Uint8Array(12);
    crypto.getRandomValues(bytes);
    return Array.prototype.map
      .call(bytes, function (b) {
        return ("0" + b.toString(16)).slice(-2);
      })
      .join("");
  }

  function getSessionId() {
    try {
      var existing = localStorage.getItem("cc_sid");
      if (existing) return existing;
    } catch (e) {}
    var fresh = newSessionId();
    try {
      localStorage.setItem("cc_sid", fresh);
    } catch (e) {}
    return fresh;
  }

  function readUtm() {
    var out = {};
    try {
      new URLSearchParams(location.search).forEach(function (value, key) {
        if (key.indexOf("utm_") === 0) out[key] = value;
      });
    } catch (e) {}
    return out;
  }

  var SID = getSessionId();
  var UTM = readUtm();

  function post(path, body) {
    return fetch(API + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  function el(tag, props, children) {
    var node = document.createElement(tag);
    if (props) {
      Object.keys(props).forEach(function (k) {
        if (k === "class") node.className = props[k];
        else if (k === "text") node.textContent = props[k];
        else node.setAttribute(k, props[k]);
      });
    }
    (children || []).forEach(function (c) {
      node.appendChild(c);
    });
    return node;
  }

  // Turn plain text into DOM nodes, making http(s) URLs clickable. Never uses innerHTML.
  function linkify(text, container) {
    var re = /(https?:\/\/[^\s<>"')]+)/g;
    var last = 0;
    var match;
    while ((match = re.exec(text)) !== null) {
      if (match.index > last) container.appendChild(document.createTextNode(text.slice(last, match.index)));
      var a = el("a", { href: match[1], target: "_blank", rel: "noopener noreferrer", text: match[1] });
      container.appendChild(a);
      last = match.index + match[1].length;
    }
    if (last < text.length) container.appendChild(document.createTextNode(text.slice(last)));
  }

  // ----------------------------------------------------------------- audio
  function bytesToB64(bytes) {
    var bin = "";
    var CHUNK = 0x8000;
    for (var i = 0; i < bytes.length; i += CHUNK) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
    }
    return btoa(bin);
  }

  function f32ToB64Pcm16(f32) {
    var buf = new ArrayBuffer(f32.length * 2);
    var view = new DataView(buf);
    for (var i = 0; i < f32.length; i++) {
      var s = Math.max(-1, Math.min(1, f32[i]));
      view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return bytesToB64(new Uint8Array(buf));
  }

  function b64Pcm16ToF32(b64) {
    var bin = atob(b64);
    var n = bin.length >> 1;
    var out = new Float32Array(n);
    for (var i = 0; i < n; i++) {
      var s = (bin.charCodeAt(2 * i + 1) << 8) | bin.charCodeAt(2 * i);
      if (s >= 0x8000) s -= 0x10000;
      out[i] = s / 0x8000;
    }
    return out;
  }

  function resample(f32, fromRate, toRate) {
    if (fromRate === toRate) return f32;
    var ratio = fromRate / toRate;
    var outLen = Math.floor(f32.length / ratio);
    var out = new Float32Array(outLen);
    for (var i = 0; i < outLen; i++) {
      var pos = i * ratio;
      var i0 = Math.floor(pos);
      var i1 = Math.min(i0 + 1, f32.length - 1);
      var frac = pos - i0;
      out[i] = f32[i0] * (1 - frac) + f32[i1] * frac;
    }
    return out;
  }

  var WORKLET_SRC =
    "class CcCapture extends AudioWorkletProcessor{process(inputs){" +
    "var ch=inputs[0]&&inputs[0][0];if(ch){this.port.postMessage(new Float32Array(ch));}return true;}}" +
    "registerProcessor('cc-capture',CcCapture);";

  // ----------------------------------------------------------- build UI
  var config = null;

  function boot(cfg) {
    config = cfg;
    var accent = /^#[0-9a-fA-F]{3,8}$/.test(cfg.accent_color) ? cfg.accent_color : "#2563eb";

    var host = el("div", { id: "cc-root" });
    var shadow = host.attachShadow({ mode: "open" });

    var style = el("style");
    style.textContent =
      ":host{all:initial}" +
      "*{box-sizing:border-box;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}" +
      ".brandline{display:flex;align-items:center;gap:10px}" +".brandline-logo{height:28px;width:auto}" +
      ".launcher{position:fixed;right:20px;bottom:20px;z-index:2147483000;display:flex;align-items:center;gap:10px;" +
      "background:" + accent + ";color:#fff;border:0;border-radius:999px;padding:14px 20px;font-size:15px;font-weight:600;" +
      "cursor:pointer;box-shadow:0 6px 24px rgba(0,0,0,.25);animation:pulse 2.4s ease-in-out infinite}" +
      ".launcher:hover{filter:brightness(1.08)}" +
      "@keyframes pulse{0%,100%{box-shadow:0 6px 24px rgba(0,0,0,.25)}50%{box-shadow:0 6px 32px " + accent + "99}}" +
      "@media (prefers-reduced-motion:reduce){.launcher{animation:none}}" +
      ".nudge{position:fixed;right:20px;bottom:84px;z-index:2147483000;display:none;align-items:flex-start;gap:8px;" +
      "max-width:min(280px,calc(100vw - 40px));background:#fff;color:#111;border-radius:12px;padding:10px 12px;" +
      "font-size:14px;line-height:1.35;box-shadow:0 6px 24px rgba(0,0,0,.25);cursor:pointer;border:0;text-align:left}" +
      ".nudge.show{display:flex}.nudge-x{border:0;background:none;font-size:16px;line-height:1;cursor:pointer;color:#555;padding:0}" +
      ".panel{position:fixed;right:20px;bottom:20px;z-index:2147483001;width:380px;max-width:calc(100vw - 24px);" +
      "height:560px;max-height:calc(100vh - 24px);background:#fff;color:#111;border-radius:16px;display:none;" +
      "flex-direction:column;overflow:hidden;box-shadow:0 12px 48px rgba(0,0,0,.3)}" +
      ".panel.open{display:flex}" +
      ".a2ui-cards{width:100%;min-width:0;white-space:normal}.a2ui-cards a2ui-surface{margin-block:12px}" +
      ".head{background:" + accent + ";color:#fff;padding:14px 16px;display:flex;align-items:center;justify-content:space-between}" +
      ".head b{font-size:15px}.head small{display:block;opacity:.85;font-size:12px;font-weight:400}" +
      ".close{background:transparent;border:0;color:#fff;font-size:22px;cursor:pointer;line-height:1}" +
      ".log{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:8px;background:#f6f7f9}" +
      ".b{max-width:86%;padding:9px 12px;border-radius:14px;font-size:14px;line-height:1.45;white-space:pre-wrap;word-wrap:break-word}" +
      ".b a{color:inherit;text-decoration:underline}" +
      ".b.assistant{background:#fff;border:1px solid #e3e5e8;align-self:flex-start}" +
      ".b.user{background:" + accent + ";color:#fff;align-self:flex-end}" +
      ".b.note{align-self:center;background:transparent;color:#555;font-size:12px}" +
      ".status{min-height:20px;padding:2px 14px;font-size:12px;color:#555;background:#f6f7f9}" +
      ".bar{display:flex;gap:8px;padding:10px;border-top:1px solid #e3e5e8;background:#fff}" +
      ".bar input{flex:1;border:1px solid #cfd3d8;border-radius:999px;padding:10px 14px;font-size:16px;outline:none}" +
      ".bar input:focus{border-color:" + accent + "}" +
      ".btn{border:0;border-radius:999px;width:40px;height:40px;cursor:pointer;font-size:16px;background:" + accent + ";color:#fff}" +
      ".btn.mic.on{background:#dc2626}" +
      ".btn[disabled]{opacity:.5;cursor:default}" +
      ".foot{padding:6px 12px 10px;font-size:11px;color:#666;text-align:center;background:#fff}" +
      "@media (max-width:480px){.panel{right:0;bottom:0;width:100vw;max-width:100vw;height:100vh;height:100dvh;max-height:100vh;max-height:100dvh;border-radius:0}}"
      // On a phone the long call-to-action made a half-screen-wide bar that covered the page
      // content it was selling. The mark alone is the launcher there; the label stays for
      // screen readers through the button's aria-label.
      + "@media (max-width:600px){.launcher{width:56px;height:56px;padding:0;border-radius:50%;justify-content:center;font-size:22px}"
      + ".launcher span:last-child{display:none}}";

    if (script.getAttribute("data-compact") === "1") {
      style.textContent += ".launcher{width:56px;height:56px;padding:0;border-radius:50%;justify-content:center;font-size:22px}.launcher span:last-child{display:none}";
    }
    var launcher = el("button", { class: "launcher", type: "button", "aria-label": "Open AI guide" }, [
      el("span", { text: "\u{1F4AC}" }),
      el("span", { text: cfg.cta_text }),
    ]);

    var log = el("div", { class: "log", role: "log", "aria-live": "polite" });
    var status = el("div", { class: "status", role: "status" });
    var input = el("input", { type: "text", placeholder: "Type your question…", "aria-label": "Message", maxlength: "1000" });
    var sendBtn = el("button", { class: "btn", type: "button", "aria-label": "Send", text: "➤" });
    var micBtn = el("button", { class: "btn mic", type: "button", "aria-label": "Talk to the AI guide", text: "\u{1F3A4}" });
    var closeBtn = el("button", { class: "close", type: "button", "aria-label": "Close", text: "×" });

    var bar = el("div", { class: "bar" }, [input]);
    var voiceSupported =
      cfg.voice_enabled && navigator.mediaDevices && navigator.mediaDevices.getUserMedia && "WebSocket" in window;
    if (voiceSupported) bar.appendChild(micBtn);
    bar.appendChild(sendBtn);
    var recordChoice = el("input", { type: "checkbox", "aria-label": "Record this voice conversation" });
    var recordingSupported = typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported &&
      ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].some(function (mime) { return MediaRecorder.isTypeSupported(mime); });
    var recordLabel = el("label", { class: "foot" }, [recordChoice, document.createTextNode("Record this conversation for the business. Audio is kept for 30 days.")]);
    recordLabel.hidden = !(cfg.recording_available && recordingSupported);


    var nudgeText = el("span", { text: NUDGE_TEXT || "Questions? Ask our AI guide." });
    var nudgeClose = el("button", { class: "nudge-x", type: "button", "aria-label": "Dismiss", text: "×" });
    var nudge = el("div", { class: "nudge", role: "status" }, [nudgeText, nudgeClose]);

    var panel = el("div", { class: "panel", role: "dialog", "aria-label": cfg.name + " AI guide" }, [
      el("div", { class: "head" }, [
        (function(){
          var brand = el("div", { class: "brandline" }, [
            el("div", {}, [el("b", { text: cfg.name }), el("small", { text: "AI guide" })]),
          ]);
          if (cfg.logo_url) brand.insertBefore(el("img", { src: cfg.logo_url, alt: "", class: "brandline-logo" }), brand.firstChild);
          return brand;
        })(),
        closeBtn,
      ]),
      log,
      status,
      bar,
      recordLabel,
      el("div", { class: "foot", text: "You are chatting with an AI. It can make mistakes. Conversations may be saved to help the team follow up." }),
    ]);

    // A site with a strict Content-Security-Policy blocks inline CSS, and an unstyled widget is an
    // invisible one: trendibizz.com's own policy did exactly this and the launcher never appeared.
    // Two things keep us clear of that: the sheet is adopted as a constructable stylesheet (not an
    // inline <style> element), and nothing here sets a style="..." attribute -- those are blocked by
    // style-src just the same. Use classes; only assign element.style for values we compute at
    // runtime, which CSP permits.
    try {
      var sheet = new CSSStyleSheet();
      sheet.replaceSync(style.textContent);
      shadow.adoptedStyleSheets = [sheet];
    } catch (e) {
      shadow.appendChild(style);
    }
    shadow.appendChild(launcher);
    shadow.appendChild(nudge);
    shadow.appendChild(panel);
    document.body.appendChild(host);

    // --------------------------------------------------------- messages
    function addMsg(role, text) {
      var bubble = el("div", { class: "b " + role });
      linkify(text, bubble);
      log.appendChild(bubble);
      log.scrollTop = log.scrollHeight;
      return bubble;
    }

    function setStatus(text) {
      status.textContent = text || "";
    }

    function hideNudge() { nudge.classList.remove("show"); }
    nudgeClose.addEventListener("click", function (ev) { ev.stopPropagation(); hideNudge(); });
    nudge.addEventListener("click", function () { openPanel(); });
    var greeted = false;
    function openPanel() {
      panel.classList.add("open");
      hideNudge();
      launcher.style.display = "none";
      if (!greeted) {
        greeted = true;
        addMsg("assistant", cfg.greeting);
      }
      input.focus();
    }
    function closePanel() {
      stopVoice();
      panel.classList.remove("open");
      launcher.style.display = "flex";
    }
    launcher.addEventListener("click", openPanel);
    closeBtn.addEventListener("click", closePanel);
    // The host website can open the assistant without submitting a message,
    // starting voice, or reaching into the widget's shadow DOM.
    window.addEventListener("concierge:open", openPanel);
    window.__ccWidgetReady = true;
    window.dispatchEvent(new Event("concierge:ready"));

    // Lazy, same-origin renderer: ordinary text chat pays no A2UI download cost.
    var rendererPromise;
    var uiQueue = Promise.resolve();
    function renderA2UI(message) {
      uiQueue = uiQueue.then(async function () {
        if (!rendererPromise) rendererPromise = new Promise(function (resolve, reject) {
          function ready() {
            var cards = el("div", {class: "a2ui-cards", "aria-label": "Chat forms"});
            log.appendChild(cards);
            resolve(window.ConciergeA2UI.create(cards, async function (action) {
              setStatus("Saving request…");
              try {
                var response = await post("/api/v1/chat/action", Object.assign({key: KEY, session_id: SID, page_url: location.href}, action));
                if (!response.ok) throw new Error("Request could not be saved. Check the fields and try again.");
                var result = await response.json();
                addMsg("assistant", result.reply);
                (result.a2ui || []).forEach(renderA2UI);
                setStatus("Request saved.");
              } catch (error) { setStatus(error.message || "Request could not be saved. Please try again."); throw error; }
            }));
          }
          if (window.ConciergeA2UI) { ready(); return; }
          var renderer = el("script", {src: API + "/a2ui-renderer.js"});
          if (SCRIPT_NONCE) renderer.nonce = SCRIPT_NONCE;
          renderer.onload = ready;
          renderer.onerror = reject;
          document.head.appendChild(renderer);
        });
        var adapter = await rendererPromise;
        await adapter.receive(message);
        log.scrollTop = log.scrollHeight;
      }).catch(function () { setStatus("Forms are unavailable. Please send your request as a chat message."); });
    }
    // -------------------------------------------------------------- chat
    var busy = false;
    async function sendText() {
      var text = input.value.trim();
      if (!text || busy) return;
      input.value = "";
      chatStarted = true;
      busy = true;
      sendBtn.disabled = true;
      addMsg("user", text);
      var typing = addMsg("assistant", "…");
      try {
        var res = await fetch(API + "/api/v1/chat/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            key: KEY,
            session_id: SID,
            message: text,
            a2ui_version: "0.8",
            page_url: location.href,
            utm: UTM,
          }),
        });
        if (res.status === 429) {
          typing.remove();
          addMsg("note", "You're sending messages quickly - please wait a moment.");
        } else if (!res.ok) {
          typing.remove();
          addMsg("assistant", "Sorry, I'm having trouble right now. Please try again in a moment.");
        } else {
          var reader = res.body.getReader();
          var decoder = new TextDecoder();
          var buffer = "";
          var wrote = false;
          while (true) {
            var step = await reader.read();
            if (step.done) break;
            buffer += decoder.decode(step.value, { stream: true });
            var parts = buffer.split("\n\n");
            buffer = parts.pop();
            for (var i = 0; i < parts.length; i++) {
              var line = parts[i].trim();
              if (line.indexOf("data: ") !== 0) continue;
              var event;
              try { event = JSON.parse(line.slice(6)); } catch (e) { continue; }
              if (event.type === "a2ui") {
                renderA2UI(event.message);
              } else if (event.type === "token") {
                if (!wrote) { typing.textContent = ""; wrote = true; }
                typing.textContent += event.text;
              } else if (event.type === "replace") {
                typing.textContent = event.text; wrote = true;
              } else if (event.type === "done") {
                if (event.reply && !wrote) typing.textContent = event.reply;
                else if (event.suppressed && !wrote && !event.reply) {
                  // A person on the team has taken over: no AI reply is coming, so drop the dots.
                  typing.remove();
                  addMsg("note", "A team member is reading this and will reply here.");
                }
                if (event.appointment) addMsg("note", "✓ " + event.appointment);
                else if (event.lead_captured) addMsg("note", "✓ Your details were sent to the team.");
              } else if (event.type === "error" && !wrote) {
                typing.textContent = "Sorry, I'm having trouble right now. Please try again in a moment.";
              }
            }
          }
        }
      } catch (e) {
        typing.remove();
        addMsg("assistant", "Sorry, I couldn't reach the server. Please check your connection and try again.");
      } finally {
        busy = false;
        sendBtn.disabled = false;
        input.focus();
      }
    }
    // A person on the team can reply live. Poll for those replies while the panel is open.
    var lastOwnerKey = "cc_last_owner_" + SID;
    var lastOwnerId = 0;
    try { lastOwnerId = parseInt(localStorage.getItem(lastOwnerKey) || "0", 10) || 0; } catch (e) {}
    var pollTimer = null;
    var pollBackoffUntil = 0;
    var chatStarted = false;  // only poll once the visitor has written something
    async function pollOwner() {
      if (!chatStarted || !panel.classList.contains("open") || document.hidden) return;
      if (Date.now() < pollBackoffUntil) return;
      try {
        var res = await fetch(API + "/api/v1/chat/poll?key=" + encodeURIComponent(KEY) +
          "&session_id=" + encodeURIComponent(SID) + "&after=" + lastOwnerId);
        if (res.status === 429) {
          pollBackoffUntil = Date.now() + 60000;
          return;
        }
        if (!res.ok) return;
        var data = await res.json();
        (data.messages || []).forEach(function (m) {
          if (m.id > lastOwnerId) {
            lastOwnerId = m.id;
            try { localStorage.setItem(lastOwnerKey, String(lastOwnerId)); } catch (e) {}
          }
          addMsg("assistant", m.text);
        });
      } catch (e) { /* the next tick tries again */ }
    }
    pollTimer = setInterval(pollOwner, 5000);
    sendBtn.addEventListener("click", sendText);
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
        ev.preventDefault();
        sendText();
      }
    });

    // ------------------------------------------------------------- voice
    var voiceSID = SID;
    var voiceSession = null;
    var voiceLogRequests = [];
    var voiceToolRequests = [];
    var voiceToolIds = new Set();
    var recordingDestination = null;
    var recorder = null;
    var recordingResult = Promise.resolve(null);
    var voiceTimer = null;
    var ws = null;
    var stream = null;
    var actx = null;
    var captureNode = null;
    var sink = null;
    var playing = [];
    var nextTime = 0;
    var curItemId = null;
    var curItemStart = 0;
    var pendingCalls = [];
    var userText = "";
    var completedInputIds = new Set();
    var assistantText = "";
    var voiceActive = false;
    var voiceReady = false;
    var voiceAdapter = null;
    var sampleBuffer = [];
    var sampleCount = 0;
    var textDecoder = typeof TextDecoder !== "undefined" ? new TextDecoder() : null;

    function wsSend(obj) {
      if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj));
    }

    function logVoice(role, text) {
      text = (text || "").trim();
      if (!text) return;
      addMsg(role, text);
      var saved = post("/api/v1/voice/log", {
        key: KEY,
        session_id: voiceSID,
        role: role,
        text: text.slice(0, 4000),
        page_url: location.href,
        utm: UTM,
      }).then(function (res) { if (!res.ok) throw new Error("Transcript could not be saved"); });
      saved.catch(function () { setStatus("Some transcript text could not be saved."); });
      voiceLogRequests.push(saved);
    }

    function playChunk(b64) {
      if (!actx) return;
      var f32 = b64Pcm16ToF32(b64);
      if (!f32.length) return;
      var buf = actx.createBuffer(1, f32.length, 24000);
      buf.copyToChannel(f32, 0);
      var src = actx.createBufferSource();
      src.buffer = buf;
      src.connect(actx.destination);
      if (recordingDestination) src.connect(recordingDestination);
      var startAt = Math.max(actx.currentTime + 0.02, nextTime);
      src.start(startAt);
      nextTime = startAt + buf.duration;
      playing.push(src);
      src.onended = function () {
        var i = playing.indexOf(src);
        if (i >= 0) playing.splice(i, 1);
        if (!playing.length && voiceActive) setStatus("Listening…");
      };
    }

    // Provider adapters. The server returns a protocol, not a vendor the UI must know:
    // adding a vendor that speaks the same wire protocol reuses an adapter, and a new
    // protocol is one object here. No voice code below branches on a vendor name.
    var VOICE_ADAPTERS = {
      "gemini-live": {
        connect: function (data) {
          var sep = data.url.indexOf("?") >= 0 ? "&" : "?";
          return new WebSocket(data.url + sep + "access_token=" + encodeURIComponent(data.token));
        },
        onOpen: function (data) {
          wsSend({ setup: { model: data.model || (data.session && data.session.model) || "models/gemini-3.8-live" } });
        },
        sendAudio: function (merged) {
          var pcm = resample(merged, actx.sampleRate, 16000);
          wsSend({
            realtimeInput: {
              audio: { data: f32ToB64Pcm16(pcm), mimeType: "audio/pcm;rate=16000" },
            },
          });
        },
        truncate: function () {},
        onEvent: function () { return false; }, // false => the Gemini handler below
      },
      "openai-realtime": {
        connect: function (data) {
          var sep = data.url.indexOf("?") >= 0 ? "&" : "?";
          // Ephemeral client secret in a subprotocol, never in the URL.
          return new WebSocket(data.url + sep + "model=" + encodeURIComponent(data.model),
                               ["realtime", "openai-insecure-api-key." + data.token]);
        },
        onOpen: function () {},
        sendAudio: function (merged) {
          wsSend({ type: "input_audio_buffer.append", audio: f32ToB64Pcm16(resample(merged, actx.sampleRate, 24000)) });
        },
        truncate: function () {
          // Only truncate an item still being heard; see the finished-item guard in tests.
          if (curItemId && actx && playing.length) {
            var playedMs = Math.max(0, Math.floor((actx.currentTime - curItemStart) * 1000));
            wsSend({ type: "conversation.item.truncate", item_id: curItemId, content_index: 0, audio_end_ms: playedMs });
          }
        },
        onEvent: function (ev) { onOpenAIEvent(ev); return true; },
      },
    };

    function interrupt() {
      // The adapter owns the vendor's barge-in form. OpenAI truncates only an item the
      // visitor is still hearing; Gemini needs no client-side truncate.
      if (voiceAdapter) voiceAdapter.truncate();
      curItemId = null;
      playing.forEach(function (s) {
        try {
          s.stop();
        } catch (e) {}
      });
      playing = [];
      nextTime = 0;
    }

    function onSamples(f32) {
      if (!voiceActive || !voiceReady || !actx) return;
      sampleBuffer.push(f32);
      sampleCount += f32.length;
      // Send ~100ms batches at 16kHz PCM16 LE mono (Gemini Live input format).
      if (sampleCount < Math.floor(actx.sampleRate / 10)) return;
      var merged = new Float32Array(sampleCount);
      var offset = 0;
      sampleBuffer.forEach(function (chunk) {
        merged.set(chunk, offset);
        offset += chunk.length;
      });
      sampleBuffer = [];
      sampleCount = 0;
      (voiceAdapter || VOICE_ADAPTERS["gemini-live"]).sendAudio(merged);
    }

    async function startMic() {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (!voiceActive) { stream.getTracks().forEach(function (track) { track.stop(); }); stream = null; return; }
      var AC = window.AudioContext || window.webkitAudioContext;
      try {
        actx = new AC({ sampleRate: 24000 });
      } catch (e) {
        actx = new AC();
      }
      if (actx.state === "suspended") await actx.resume();
      if (!voiceActive) return;

      var source = actx.createMediaStreamSource(stream);
      if (voiceSession && voiceSession.recording) {
        recordingDestination = actx.createMediaStreamDestination();
        source.connect(recordingDestination);
        var mime = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find(function (type) { return MediaRecorder.isTypeSupported(type); });
        var chunks = [], total = 0;
        recorder = new MediaRecorder(recordingDestination.stream, { mimeType: mime, audioBitsPerSecond: 48000 });
        recordingResult = new Promise(function (resolve) {
          recorder.ondataavailable = function (event) {
            if (event.data.size) { chunks.push(event.data); total += event.data.size; }
            if (total > 11 * 1024 * 1024 && recorder && recorder.state === "recording") {
              recorder.stop(); addMsg("note", "The audio recording reached its size limit. The conversation can continue without recording.");
            }
          };
          recorder.onstop = function () { resolve(new Blob(chunks, { type: mime })); };
          recorder.onerror = function () { resolve(null); addMsg("note", "Audio recording failed. Text transcription can continue."); };
        });
        recorder.start(1000);
      }

      sink = actx.createGain();
      sink.gain.value = 0; // keeps the capture graph running without echoing the mic
      sink.connect(actx.destination);

      var usedWorklet = false;
      if (actx.audioWorklet && window.AudioWorkletNode) {
        try {
          var url = URL.createObjectURL(new Blob([WORKLET_SRC], { type: "application/javascript" }));
          await actx.audioWorklet.addModule(url);
          URL.revokeObjectURL(url);
          if (!voiceActive || !actx) return;
          captureNode = new AudioWorkletNode(actx, "cc-capture");
          captureNode.port.onmessage = function (ev) {
            onSamples(ev.data);
          };
          source.connect(captureNode);
          captureNode.connect(sink);
          usedWorklet = true;
        } catch (e) {
          usedWorklet = false; // e.g. the host page's CSP blocks blob: workers
        }
      }
      if (!voiceActive || !actx) return;
      if (!usedWorklet) {
        captureNode = actx.createScriptProcessor(2048, 1, 1);
        captureNode.onaudioprocess = function (ev) {
          onSamples(new Float32Array(ev.inputBuffer.getChannelData(0)));
        };
        source.connect(captureNode);
        captureNode.connect(sink);
      }
    }

    async function runToolCall(ev) {
      var args = ev.args && typeof ev.args === "object" ? ev.args : {};
      if (typeof ev.arguments === "string") {
        try {
          args = JSON.parse(ev.arguments || "{}");
        } catch (e) {}
      }
      var result;
      try {
        var res = await post("/api/v1/tools/" + encodeURIComponent(ev.name), {
          key: KEY,
          session_id: voiceSID,
          args: args,
          voice_session_id: voiceSession ? voiceSession.id : null,
          voice_session_token: voiceSession ? voiceSession.token : "",
          page_url: location.href,
          utm: UTM,
        });
        result = await res.json();
      } catch (e) {
        result = { ok: false, error: "Network error" };
      }
      if (ev.name === "capture_lead" && result.ok) addMsg("note", "✓ Your details were sent to the team.");
      if (ev.name === "request_conversation_copy" && result.ok) addMsg("note", "Your copy is requested for after the conversation is saved. Delivery has not been confirmed yet.");
      if (ev.name === "book_appointment" && result.ok && result.confirmation) addMsg("note", "✓ " + result.confirmation);
      if (ev.name === "get_booking_link" && result.ok && result.booking_url) addMsg("assistant", "Book here: " + result.booking_url);
      return { id: ev.call_id, name: ev.name, response: result };
    }

    // OpenAI reports our own interruption housekeeping (truncating an item, cancelling a
    // response) as an error event. The telephone bridge ignores these; the browser must too,
    // otherwise a normal barge-in looks like a failure to the visitor.
    function isBenignVoiceError(ev) {
      var err = ev && ev.error && typeof ev.error === "object" ? ev.error : {};
      var text = ((err.code || "") + " " + (err.message || "")).toLowerCase();
      return text.indexOf("truncat") >= 0 || text.indexOf("cancel") >= 0;
    }

    // OpenAI Realtime events -> same widget behaviour as the Gemini handler below.
    function onOpenAIEvent(ev) {
      var t = ev.type || "";
      if (t === "session.created") {
        // The client secret already carries the locked session, so created is the ready signal.
        if (!voiceReady) {
          voiceReady = true;
          wsSend({ type: "conversation.item.create", item: { type: "message", role: "user", content: [{ type: "input_text", text: "[The visitor just started a voice conversation. Greet them briefly as the AI guide and ask how you can help.]" }] } });
          wsSend({ type: "response.create" });
          setStatus("Listening…");
        }
      } else if (t === "error") {
        console.warn("[concierge] voice error", ev);
        if (!isBenignVoiceError(ev)) setStatus("Voice hit a problem.");
      } else if (t === "input_audio_buffer.speech_started") {
        interrupt();
        if (assistantText) { logVoice("assistant", assistantText); assistantText = ""; }
      } else if (t === "conversation.item.input_audio_transcription.completed") {
        if (ev.transcript && ev.transcript.trim()) {
          if (ev.item_id && completedInputIds.has(ev.item_id)) return;
          if (ev.item_id) completedInputIds.add(ev.item_id);
          logVoice("user", ev.transcript);
        }
      } else if (t === "response.output_audio.delta") {
        if (ev.delta) {
          setStatus("Speaking…");
          if (ev.item_id && ev.item_id !== curItemId) {
            curItemId = ev.item_id;
            curItemStart = Math.max(actx ? actx.currentTime + 0.02 : 0, nextTime);
          }
          playChunk(ev.delta);
        }
      } else if (t === "response.output_audio_transcript.delta") {
        assistantText += ev.delta || "";
      } else if (t === "response.output_audio_transcript.done") {
        var said = (ev.transcript || assistantText || "").trim();
        assistantText = "";
        if (said) logVoice("assistant", said);
      } else if (t === "response.output_item.done" && ev.item && ev.item.type === "function_call") {
        var fc = ev.item;
        if (!fc.call_id || voiceToolIds.has(fc.call_id) || voiceToolIds.size >= 40) return;
        voiceToolIds.add(fc.call_id);
        var args = {};
        try { args = JSON.parse(fc.arguments || "{}"); } catch (e) {}
        var req = runToolCall({ call_id: fc.call_id, name: fc.name, args: args });
        voiceToolRequests.push(req);
        req.then(function (r) {
          wsSend({ type: "conversation.item.create", item: { type: "function_call_output", call_id: r.id, output: JSON.stringify(r.response) } });
          wsSend({ type: "response.create" });
        });
      }
    }

    function onServerEvent(raw) {
      var ev;
      try {
        ev = JSON.parse(raw);
      } catch (e) {
        return;
      }
      if (voiceAdapter && voiceAdapter.onEvent(ev)) return;
      if (ev.setupComplete) {
        if (!voiceReady) {
          voiceReady = true;
          wsSend({
            clientContent: {
              turns: [{
                role: "user",
                parts: [{ text: "[The visitor just started a voice conversation. Greet them briefly as the AI guide and ask how you can help.]" }],
              }],
              turnComplete: true,
            },
          });
          setStatus("Listening…");
        }
        return;
      }
      if (ev.error) {
        console.warn("[concierge] voice error", ev);
        setStatus("Voice hit a problem.");
        return;
      }
      if (ev.serverContent) {
        var sc = ev.serverContent;
        if (sc.interrupted) {
          interrupt();
          if (assistantText) {
            logVoice("assistant", assistantText);
            assistantText = "";
          }
        }
        if (sc.inputTranscription) {
          if (typeof sc.inputTranscription.text === "string" && sc.inputTranscription.text) {
            userText += sc.inputTranscription.text;
          }
          if (sc.inputTranscription.finished && userText) {
            logVoice("user", userText);
            userText = "";
          }
        }
        if (sc.modelTurn && Array.isArray(sc.modelTurn.parts)) {
          sc.modelTurn.parts.forEach(function (part) {
            if (part && part.inlineData && part.inlineData.data) {
              if (userText) {
                logVoice("user", userText);
                userText = "";
              }
              setStatus("Speaking…");
              playChunk(part.inlineData.data);
            }
          });
        }
        if (sc.outputTranscription) {
          if (typeof sc.outputTranscription.text === "string" && sc.outputTranscription.text) {
            if (userText) {
              logVoice("user", userText);
              userText = "";
            }
            assistantText += sc.outputTranscription.text;
          }
          if (sc.outputTranscription.finished && assistantText) {
            logVoice("assistant", assistantText);
            assistantText = "";
          }
        }
        if (sc.turnComplete) {
          if (assistantText) {
            logVoice("assistant", assistantText);
            assistantText = "";
          }
        }
      }
      if (ev.toolCall && Array.isArray(ev.toolCall.functionCalls)) {
        var calls = [];
        ev.toolCall.functionCalls.forEach(function (fc) {
          if (!fc || !fc.id || voiceToolIds.has(fc.id) || voiceToolIds.size >= 40) return;
          voiceToolIds.add(fc.id);
          var req = runToolCall({ call_id: fc.id, name: fc.name, args: fc.args || {} });
          calls.push(req);
          voiceToolRequests.push(req);
        });
        if (calls.length) {
          Promise.all(calls).then(function (responses) {
            wsSend({ toolResponse: { functionResponses: responses } });
          });
        }
      }
    }

    async function finishVoice(savedSession, savedLogs, savedTools, savedRecording) {
      if (!savedSession) return;
      try {
        var logResults = await Promise.allSettled(savedLogs.concat(savedTools));
        if (logResults.some(function (result) { return result.status === "rejected"; })) addMsg("note", "Part of the conversation could not be saved. Please tell the team if anything is missing.");
        var blob = await savedRecording;
        if (blob && blob.size) {
          var uploaded = await fetch(API + "/api/v1/voice/sessions/" + encodeURIComponent(savedSession.id) + "/recording", {
            method: "POST", headers: { "Content-Type": blob.type, "X-Voice-Session-Token": savedSession.token }, body: blob,
          });
          if (!uploaded.ok) addMsg("note", "The audio recording could not be saved. The team will still receive the saved text.");
        }
        var finished = await fetch(API + "/api/v1/voice/sessions/" + encodeURIComponent(savedSession.id) + "/finish", {
          method: "POST", headers: { "X-Voice-Session-Token": savedSession.token },
        });
        if (!finished.ok) throw new Error("Conversation completion could not be saved");
        var completion = await finished.json();
        if (completion.delivery) addMsg("note", completion.delivery.status === "not_queued" ? "Your copy could not be queued: " + completion.delivery.note : "Your copy is queued for delivery. It has not been confirmed sent.");
      } catch (error) { addMsg("note", "The conversation could not be fully saved. Please contact the team if you need to follow up."); }
    }

    function stopVoice() {
      if (userText) logVoice("user", userText);
      if (assistantText) logVoice("assistant", assistantText);
      userText = "";
      assistantText = "";
      voiceActive = false;
      voiceReady = false;
      if (voiceTimer) { clearTimeout(voiceTimer); voiceTimer = null; }
      var savedSession = voiceSession, savedLogs = voiceLogRequests.slice(), savedTools = voiceToolRequests.slice(), savedRecording = recordingResult;
      voiceSession = null; voiceLogRequests = []; voiceToolRequests = []; recordingResult = Promise.resolve(null);
      if (recorder && recorder.state === "recording") recorder.stop();
      recorder = null; recordingDestination = null;
      recordChoice.disabled = false;
      finishVoice(savedSession, savedLogs, savedTools, savedRecording);
      micBtn.classList.remove("on");
      interrupt();
      if (ws) {
        try {
          ws.close();
        } catch (e) {}
        ws = null;
      }
      if (captureNode) {
        try {
          captureNode.disconnect();
        } catch (e) {}
        captureNode = null;
      }
      if (stream) {
        stream.getTracks().forEach(function (t) {
          t.stop();
        });
        stream = null;
      }
      if (actx) {
        try {
          actx.close();
        } catch (e) {}
        actx = null;
      }
      voiceAdapter = null;
      pendingCalls = [];
      userText = "";
      assistantText = "";
      sampleBuffer = [];
      sampleCount = 0;
      setStatus("");
    }

    window.addEventListener("pagehide", function () {
      if (!voiceActive && !voiceSession) return;
      var savedSession = voiceSession;
      if (userText) {
        try {
          fetch(API + "/api/v1/voice/log", {
            method: "POST", keepalive: true,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ key: KEY, session_id: sessionId, role: "user", text: userText, page_url: location.href }),
          });
        } catch (e) {}
      }
      if (savedSession) {
        voiceSession = null;
        try {
          fetch(API + "/api/v1/voice/sessions/" + encodeURIComponent(savedSession.id) + "/finish", {
            method: "POST", keepalive: true,
            headers: { "X-Voice-Session-Token": savedSession.token },
          });
        } catch (e) {}
      }
    });

    async function startVoice() {
      voiceActive = true;
      micBtn.disabled = true;
      voiceSID = newSessionId(); voiceLogRequests = []; voiceToolRequests = []; voiceToolIds.clear(); completedInputIds.clear();
      recordChoice.disabled = true;
      micBtn.classList.add("on");
      setStatus("Connecting…");
      try {
        var res = await post("/api/v1/voice/token", { key: KEY, session_id: voiceSID, recording_consent: !!(cfg.recording_available && recordingSupported && recordChoice.checked) });
        if (!res.ok) {
          var detail = "";
          try {
            detail = (await res.json()).detail || "";
          } catch (e) {}
          throw new Error(detail || "Voice is unavailable right now.");
        }
        var data = await res.json();
        if (!voiceActive) return;
        voiceSession = data.voice_session;
        await startMic();
        if (!voiceActive) { stopVoice(); return; }
        voiceTimer = setTimeout(stopVoice, 10 * 60 * 1000);

        // The server names the wire protocol; the adapter owns transport and framing.
        // Model, instructions and tools are still locked server-side in both cases.
        var protocol = data.protocol || (data.provider === "openai_realtime" ? "openai-realtime" : "gemini-live");
        voiceAdapter = VOICE_ADAPTERS[protocol] || VOICE_ADAPTERS["gemini-live"];
        var activeSocket = voiceAdapter.connect(data);
        activeSocket.binaryType = "arraybuffer";
        ws = activeSocket;
        ws.onopen = function () {
          voiceAdapter.onOpen(data);
        };
        ws.onmessage = function (ev) {
          if (ws !== activeSocket || !voiceActive) return;
          if (typeof ev.data === "string") {
            onServerEvent(ev.data);
          } else if (ev.data instanceof ArrayBuffer && textDecoder) {
            onServerEvent(textDecoder.decode(ev.data));
          } else if (ev.data && typeof ev.data.text === "function") {
            ev.data.text().then(function (txt) {
              if (ws === activeSocket && voiceActive) onServerEvent(txt);
            });
          }
        };
        ws.onerror = function () {
          setStatus("Voice connection failed.");
        };
        ws.onclose = function () {
          if (ws === activeSocket && voiceActive) {
            stopVoice();
            setStatus("Voice ended. You can keep typing.");
          }
        };
      } catch (e) {
        stopVoice();
        var denied = e && e.name === "NotAllowedError";
        setStatus(denied ? "Microphone access was blocked." : (e && e.message) || "Voice is unavailable right now.");
      } finally { micBtn.disabled = false; }
    }

    micBtn.addEventListener("click", function () {
      if (voiceActive) stopVoice();
      else startVoice();
    });

    if (AUTOOPEN) setTimeout(openPanel, 600);

    if (NUDGE_SECONDS > 0 && !AUTOOPEN && nudgeAppliesToPath(location.pathname)) {
      var NUDGE_KEY = "cc_nudge_" + KEY;
      var already = false;
      try { already = sessionStorage.getItem(NUDGE_KEY) === "1"; } catch (e) {}
      if (!already) {
        setTimeout(function () {
          if (panel.classList.contains("open")) return;
          nudge.classList.add("show");
          try { sessionStorage.setItem(NUDGE_KEY, "1"); } catch (e) {}
        }, NUDGE_SECONDS * 1000);
      }
    }
  }

  // One request, no retry and an empty catch: a transient 429 from the CDN left a customer staring at
  // a page with no chat and no explanation, and the business never knew. Retry briefly instead, and
  // when the visitor is meant to be chatting with us right now (our hosted page), say so.
  var ATTEMPTS = [0, 900, 2500, 6000];
  // The zone throttles /api/v1/* hard (measured: ~3 requests per 10 seconds per IP), so a visitor
  // reloading the page used to be the visitor getting blocked. Cache the config for the session.
  var CACHE_KEY = "cc.cfg." + KEY;
  function cachedConfig() {
    try {
      var raw = sessionStorage.getItem(CACHE_KEY);
      if (!raw) return null;
      var held = JSON.parse(raw);
      if (!held || !held.at || Date.now() - held.at > 300000) return null;
      return held.cfg;
    } catch (e) { return null; }
  }
  function rememberConfig(cfg) {
    try { sessionStorage.setItem(CACHE_KEY, JSON.stringify({at: Date.now(), cfg: cfg})); } catch (e) {}
  }
  function start(cfg) {
    if (!cfg) return;
    if (document.body) boot(cfg);
    else document.addEventListener("DOMContentLoaded", function () { boot(cfg); });
  }
  var held = cachedConfig();
  if (held) { start(held); return; }
  function attempt(n) {
    fetch(API + "/api/v1/widget-config?key=" + encodeURIComponent(KEY), {cache: "no-store"})
      .then(function (r) {
        return r.ok ? r.json() : Promise.reject(new Error("config " + r.status));
      })
      .then(function (cfg) {
        if (!cfg) return;
        rememberConfig(cfg);
        start(cfg);
      })
      .catch(function () {
        if (n + 1 < ATTEMPTS.length) {
          setTimeout(function () { attempt(n + 1); }, ATTEMPTS[n + 1]);
          return;
        }
        if (AUTOOPEN) {
          var note = document.createElement("div");
          note.setAttribute("role", "status");
          note.style.cssText = "position:fixed;left:16px;bottom:16px;max-width:320px;background:#fff;" +
            "color:#111;border:1px solid #ddd;border-radius:10px;padding:12px 14px;font:14px/1.5 " +
            "system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.12);z-index:2147483647";
          note.textContent = "The chat is temporarily unavailable. Please refresh in a moment, " +
            "or contact us the usual way.";
          document.body.appendChild(note);
        }
      });
  }
  attempt(0);
})();
