// HBntory client: one REST call per question, no history sent, no framework.
// Security: every text from the server is inserted with textContent / createTextNode only (no HTML parsing).
(() => {
  "use strict";

  const cfg = window.HBNTORY_CONFIG;
  const $ = (id) => document.getElementById(id);
  const form = $("ask-form");
  const input = $("question");
  const askBtn = $("ask-btn");
  const counter = $("counter");
  const conversation = $("conversation");
  const statusBox = $("status");
  const statusText = $("status-text");
  const elapsedEl = $("elapsed");
  const cancelBtn = $("cancel-btn");
  const emptyHint = $("empty-hint");
  const exampleButtons = document.querySelectorAll(".example");

  const MAX = (cfg && cfg.maxQuestionChars) || 500;
  const TIMEOUT_MS = ((cfg && cfg.timeoutSeconds) || 300) * 1000;

  const WAIT_MESSAGES = [
    [0, "جاري البحث في المنتجات والمخزون…"],
    [30, "النموذج يفكر، قد يستغرق دقيقة…"],
    [90, "أول سؤال يأخذ وقتاً أطول لأن النموذج يُحمَّل في الذاكرة…"],
    [180, "ما زلنا ننتظر الرد، شكراً على صبرك…"],
  ];

  const ERRORS = {
    network: "لا يمكن الوصول إلى خدمة الأسئلة الآن. تأكد من الاتصال، أو حاول بعد قليل.",
    llm_unavailable: "خدمة الذكاء الاصطناعي غير متاحة حالياً. حاول بعد قليل.",
    data_unavailable: "بيانات المنتجات والمخزون غير متاحة حالياً. حاول بعد قليل.",
    llm_timeout: "استغرق تجهيز الرد وقتاً أطول من المسموح. حاول مرة أخرى، أو بسؤال أبسط.",
    llm_rate_limited: "خدمة الذكاء الاصطناعي مشغولة الآن (وصلنا لحد الأسئلة المسموح به مؤقتاً). حاول مرة أخرى بعد دقيقة.",
    timeout: "انتهى وقت الانتظار (5 دقائق) دون رد. حاول مرة أخرى.",
    cancelled: "أُلغي السؤال.",
    invalid: "السؤال غير صالح: اكتب سؤالاً من حرف واحد إلى 500 حرف.",
    server: "حدث خطأ غير متوقع في الخدمة. حاول مرة أخرى.",
    config: "إعدادات الصفحة ناقصة (config.js). أبلغ المسؤول.",
  };

  let controller = null;
  let tick = null;
  let busy = false;

  // --- helpers ------------------------------------------------------------------------------

  // English names, SKUs and prices are isolated (<bdi dir="ltr">) so that, inside Arabic text,
  // "27 inch Lab Monitor" is not shown as "inch Lab Monitor 27".
  // A run may start with "(" and end with ")" or ".", so brackets and full stops stay with it.
  const LATIN_RUN = /\(?[A-Za-z0-9][A-Za-z0-9 .,'’"()/+&:_-]*[A-Za-z0-9).]|[A-Za-z]/g;

  function appendRichText(parent, text) {
    const clean = text.replace(/\*\*(.+?)\*\*/g, "$1"); // drop Markdown bold markers
    let last = 0;
    for (const match of clean.matchAll(LATIN_RUN)) {
      if (!/[A-Za-z]/.test(match[0])) continue; // plain numbers stay inline
      if (match.index > last) parent.appendChild(document.createTextNode(clean.slice(last, match.index)));
      // " - " separates a name from a quantity ("Laptop 14 (HB-LAP-1001) - 2"): isolate each side.
      for (let part of match[0].split(/(\s[-–]\s)/)) {
        // A bracket only belongs to the English run if its partner is in the run too.
        let before = "";
        let after = "";
        const opens = (part.match(/\(/g) || []).length;
        const closes = (part.match(/\)/g) || []).length;
        if (part.startsWith("(") && opens > closes) { before = "("; part = part.slice(1); }
        if (part.endsWith(")") && closes > opens) { after = ")"; part = part.slice(0, -1); }
        if (before) parent.appendChild(document.createTextNode(before));
        if (/[A-Za-z]/.test(part)) {
          const bdi = document.createElement("bdi");
          bdi.dir = "ltr";
          if (part.length <= 24) bdi.className = "nowrap"; // keep SKUs like HB-LAP-1001 on one line
          bdi.textContent = part;
          parent.appendChild(bdi);
        } else if (part) {
          parent.appendChild(document.createTextNode(part));
        }
        if (after) parent.appendChild(document.createTextNode(after));
      }
      last = match.index + match[0].length;
    }
    if (last < clean.length) parent.appendChild(document.createTextNode(clean.slice(last)));
  }

  function timeNow() {
    return new Date().toLocaleTimeString("ar", { hour: "2-digit", minute: "2-digit" });
  }

  function addMessage(kind, text, options = {}) {
    if (emptyHint) emptyHint.remove();
    const article = document.createElement("article");
    article.className = `msg msg-${kind}`;

    const who = document.createElement("div");
    who.className = "who";
    who.textContent = kind === "user" ? "أنت" : kind === "bot" ? "المساعد" : "تنبيه";
    article.appendChild(who);

    const body = document.createElement("p");
    body.className = "text";
    body.dir = "auto";
    appendRichText(body, text);
    article.appendChild(body);

    const meta = document.createElement("div");
    meta.className = "meta";
    const bits = [timeNow()];
    if (options.seconds !== undefined) bits.push(`${options.seconds} ث`);
    meta.textContent = bits.join(" · ");
    article.appendChild(meta);

    if (Array.isArray(options.toolCalls) && options.toolCalls.length) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = `الأدوات المستخدمة (${options.toolCalls.length})`;
      details.appendChild(summary);
      const list = document.createElement("ul");
      for (const call of options.toolCalls) {
        const li = document.createElement("li");
        li.dir = "ltr";
        li.textContent = `${call.ok ? "✓" : "✗"} ${call.tool} ${JSON.stringify(call.arguments || {})}`;
        list.appendChild(li);
      }
      details.appendChild(list);
      article.appendChild(details);
    }

    if (options.retryQuestion) {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "secondary retry";
      retry.textContent = "أعد المحاولة";
      retry.addEventListener("click", () => ask(options.retryQuestion));
      article.appendChild(retry);
    }

    conversation.appendChild(article);
    article.scrollIntoView({ behavior: "smooth", block: "end" });
    return article;
  }

  function updateCounter() {
    const length = input.value.length;
    counter.textContent = `${length} / ${MAX}`;
    counter.classList.toggle("near-limit", length > MAX * 0.9);
  }

  function setBusy(isBusy) {
    busy = isBusy;
    input.disabled = isBusy;
    askBtn.disabled = isBusy;
    exampleButtons.forEach((b) => (b.disabled = isBusy));
    document.querySelectorAll(".retry").forEach((b) => (b.disabled = isBusy));
    statusBox.hidden = !isBusy;
    if (isBusy) {
      const started = Date.now();
      elapsedEl.textContent = "0";
      statusText.textContent = WAIT_MESSAGES[0][1];
      tick = setInterval(() => {
        const seconds = Math.floor((Date.now() - started) / 1000);
        elapsedEl.textContent = String(seconds);
        for (const [after, message] of WAIT_MESSAGES) if (seconds >= after) statusText.textContent = message;
      }, 1000);
    } else {
      clearInterval(tick);
      input.focus();
    }
  }

  function messageFor(status, code) {
    if (code && ERRORS[code]) return ERRORS[code];
    if (status === 400 || ["empty_question", "question_too_long", "invalid_request"].includes(code)) return ERRORS.invalid;
    if (status === 429) return ERRORS.llm_rate_limited;
    if (status === 504) return ERRORS.llm_timeout;
    if (status === 503) return ERRORS.llm_unavailable;
    return ERRORS.server;
  }

  // --- the request --------------------------------------------------------------------------

  async function ask(rawQuestion) {
    if (busy) return;
    const question = (rawQuestion || "").trim();
    if (!question) { input.focus(); return; }           // empty questions are not sent
    if (question.length > MAX) { addMessage("error", ERRORS.invalid); return; }
    if (!cfg || !cfg.apiUrl) { addMessage("error", ERRORS.config); return; }

    addMessage("user", question);
    input.value = "";
    updateCounter();
    setBusy(true);

    controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; controller.abort(); }, TIMEOUT_MS);
    const started = Date.now();
    const seconds = () => Math.round((Date.now() - started) / 1000);

    try {
      const response = await fetch(cfg.apiUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),              // only this question: no history
        signal: controller.signal,
      });
      let data = null;
      try { data = await response.json(); } catch { data = null; }

      if (response.ok && data && typeof data.answer === "string") {
        addMessage("bot", data.answer, { seconds: seconds(), toolCalls: data.tool_calls });
      } else {
        const code = data && data.error ? data.error.code : null;
        const retry = response.status === 400 ? undefined : question;
        addMessage("error", messageFor(response.status, code), { seconds: seconds(), retryQuestion: retry });
      }
    } catch (error) {
      if (error && error.name === "AbortError") {
        addMessage("error", timedOut ? ERRORS.timeout : ERRORS.cancelled, { seconds: seconds(), retryQuestion: question });
      } else {
        addMessage("error", ERRORS.network, { retryQuestion: question });
      }
    } finally {
      clearTimeout(timer);
      controller = null;
      setBusy(false);
    }
  }

  // --- events -------------------------------------------------------------------------------

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    ask(input.value);
  });

  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      ask(input.value);
    }
  });

  input.addEventListener("input", updateCounter);

  cancelBtn.addEventListener("click", () => { if (controller) controller.abort(); });

  exampleButtons.forEach((button) =>
    button.addEventListener("click", () => {
      input.value = button.dataset.question;
      updateCounter();
      input.focus();
    })
  );

  input.maxLength = MAX;
  updateCounter();
  if (!cfg || !cfg.apiUrl) addMessage("error", ERRORS.config);
})();
