(() => {
  if (window.__smartcoreBridgeInjected) return;
  window.__smartcoreBridgeInjected = true;

  const CHALLENGE_PHRASES = [
    "verify you are human",
    "verify that you are human",
    "checking your browser before accessing",
    "human verification",
    "complete the security check",
    "confirm you're not a robot",
    "i am not a robot",
    "attention required! | cloudflare",
  ];

  function isVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function detectHumanGate() {
    const title = (document.title || "").toLowerCase();
    const bodyText = ((document.body && document.body.innerText) || "").slice(0, 2500).toLowerCase();
    const combined = `${title}\n${bodyText}`;

    const challengeChecks = [
      "[class*='cf-turnstile']",
      "iframe[src*='challenges.cloudflare.com']",
      "iframe[src*='recaptcha']",
      "iframe[src*='hcaptcha']",
      "#challenge-running",
    ];
    for (const sel of challengeChecks) {
      try {
          if (Array.from(document.querySelectorAll(sel)).some(isVisible)) {
          return "Human verification / anti-bot challenge detected. Please complete it directly in this browser tab.";
        }
      } catch {}
    }

    if (title.startsWith("just a moment") || (combined.includes("just a moment") && bodyText.length < 700)) {
      return "Cloudflare challenge detected. Please complete it directly in this browser tab.";
    }
    const hasComposer = Boolean(queryFirstVisible(["#prompt-textarea", "textarea", "[contenteditable='true']"]));
    for (const phrase of CHALLENGE_PHRASES) {
      if (title.includes(phrase) || (!hasComposer && combined.includes(phrase))) {
        return `Verification check (${phrase}) detected. Complete it manually in this tab and retry.`;
      }
    }

    if (queryFirstVisible(["input[type='password']"])) {
      return "Sign-in screen detected. Please log in inside this tab first.";
    }
    return null;
  }

  const MUSE_HOST_ID = "__smartcore-muse-host";

  function collectShadowRoots(root, out) {
    for (const host of root.querySelectorAll("*")) {
      if (host.id === MUSE_HOST_ID) continue;
      if (host.shadowRoot) {
        out.push(host.shadowRoot);
        collectShadowRoots(host.shadowRoot, out);
      }
    }
    return out;
  }

  // Walking every element of a long chat page is the expensive part of a
  // poll tick, so the document-level shadow-root list is cached briefly.
  let shadowRootCache = { at: 0, roots: [] };
  function documentShadowRoots() {
    const now = Date.now();
    if (now - shadowRootCache.at > 1000) {
      shadowRootCache = { at: now, roots: collectShadowRoots(document, []) };
    }
    return shadowRootCache.roots;
  }

  function deepQuerySelectorAll(selector, root = document, results = [], seen = new Set()) {
    if (!root || typeof root.querySelectorAll !== "function") return results;
    const collect = (scope) => {
      for (const el of scope.querySelectorAll(selector)) {
        if (el.id === MUSE_HOST_ID || el.closest?.(`#${MUSE_HOST_ID}`)) continue;
        if (!seen.has(el)) {
          seen.add(el);
          results.push(el);
        }
      }
    };
    try {
      collect(root);
      // Fast path: light-DOM hits on the document are enough; skip the shadow scan.
      if (root === document && results.length > 0) return results;
      const roots = root === document ? documentShadowRoots() : collectShadowRoots(root, []);
      for (const shadow of roots) {
        if (shadow.host?.isConnected === false) continue;
        collect(shadow);
      }
    } catch {}
    return results;
  }

  function queryFirstVisible(selectors, predicate = () => true) {
    for (const sel of selectors || []) {
      try {
        for (const el of deepQuerySelectorAll(sel)) {
          if (isVisible(el) && predicate(el)) return el;
        }
      } catch {}
    }
    return null;
  }

  function cleanResponseText(raw) {
    return (raw || "")
      // Only drop a bare language label line that directly precedes a JSON object.
      .replace(/^(?:json|javascript|python|bash|plaintext)[ \t]*\n(?=[ \t]*\{)/gim, "")
      .replace(/\nCopy code\s*\n/gi, "\n")
      .trim();
  }

  // Labels/icons chat UIs render around a code block (header, copy button, footer).
  const CODE_CHROME_RE =
    /\b(?:json|javascript|typescript|python|bash|shell|plaintext|text|code(?: snippet)?|copy(?: code)?|content_copy|copied!?|use code with caution\.?|download|expand_less|expand_more)\b/gi;

  function codeLanguage(pre, code) {
    for (const el of [code, pre]) {
      const match = /(?:^|\s)(?:language|lang)-([\w+#.-]+)/i.exec(el?.className || "");
      if (match) return match[1].toLowerCase();
      const attr = el?.getAttribute?.("data-language") || el?.getAttribute?.("data-lang");
      if (attr) return attr.toLowerCase();
    }
    return "";
  }

  // When a reply is essentially one fenced block (e.g. a tool-call JSON), read
  // the raw <code> textContent so escapes and indentation survive exactly.
  function extractCodeOnlyReply(scope, renderedText) {
    const blocks = scope.querySelectorAll?.("pre") || [];
    if (blocks.length !== 1) return null;
    const pre = blocks[0];
    const code = pre.querySelector("code") || pre;
    const raw = (code.textContent || "").replace(/^\n+|\s+$/g, "");
    if (!raw.trim()) return null;
    const visibleCode = (pre.innerText || code.textContent || "").trim();
    const residual = renderedText.replace(visibleCode, "").replace(CODE_CHROME_RE, "").replace(/\s+/g, "");
    if (residual.length > 24) return null; // real prose around the block: keep the rendered text
    if (/^[[{]/.test(raw.trimStart())) return raw.trim();
    return "```" + codeLanguage(pre, code) + "\n" + raw + "\n```";
  }

  function extractResponseText(el) {
    const rendered = (el.innerText || el.textContent || "").trim();
    if (rendered) return extractCodeOnlyReply(el, rendered) ?? cleanResponseText(rendered);
    if (!el.shadowRoot) return "";
    const shadowText = (el.shadowRoot.textContent || "").trim();
    if (!shadowText) return "";
    return extractCodeOnlyReply(el.shadowRoot, shadowText) ?? cleanResponseText(shadowText);
  }

  const DEFAULT_ERROR_SELECTORS = ["[role='alert']", "[data-testid*='error' i]"];

  function isElementEnabled(el) {
    return Boolean(el && !el.disabled && !el.closest?.("[aria-disabled='true']"));
  }

  function getErrorSelectors(adapter) {
    return Array.isArray(adapter?.error_selectors) && adapter.error_selectors.length
      ? adapter.error_selectors
      : DEFAULT_ERROR_SELECTORS;
  }

  function probeSelectors(selectors) {
    const list = Array.isArray(selectors) ? selectors : [];
    const seen = new Set();
    let visible = 0;
    let enabled = 0;
    let matched = 0;
    for (const sel of list) {
      if (typeof sel !== "string" || !sel.trim()) continue;
      try {
        const hits = deepQuerySelectorAll(sel);
        if (hits.length > 0) matched += 1;
        for (const el of hits) {
          if (seen.has(el)) continue;
          seen.add(el);
          if (isVisible(el)) {
            visible += 1;
            if (isElementEnabled(el)) enabled += 1;
          }
        }
      } catch {}
    }
    return { total: seen.size, visible, enabled, matched };
  }

  function readResponseEntries(selector) {
    try {
      return deepQuerySelectorAll(selector).filter(isVisible).slice(-24)
        .map((el) => ({ el, text: extractResponseText(el) }));
    } catch {
      return [];
    }
  }

  function enabledSendButton(selectors, input) {
    const form = input.closest("form");
    for (const scope of form ? [form, document] : [document]) {
      for (const sel of selectors || []) {
        const match = deepQuerySelectorAll(sel, scope).find(el => isVisible(el) && isElementEnabled(el));
        if (match) return match;
      }
    }
    return null;
  }

  function visibleErrors(selectors) {
    const messages = new Set();
    for (const sel of selectors || []) {
      for (const { text } of readResponseEntries(sel)) {
        if (/something went wrong|error|unable to|failed|try again|حدث خطأ|حاول مرة/i.test(text)) messages.add(text);
      }
    }
    return messages;
  }

  function freshReply(entries, before, submitted, prompt) {
    if (!submitted) return "";
    const nonEmpty = entries.filter(({ text }) => text);
    const last = nonEmpty.at(-1);
    if (!last || last.text.replace(/\s+/g, " ") === prompt.trim().replace(/\s+/g, " ")) return "";
    const previous = before.texts.at(-1) || "";
    if (nonEmpty.length > before.texts.length && !before.nodes.has(last.el)) return last.text;
    if (last.text !== previous && !before.texts.includes(last.text)) {
      return previous && last.text.startsWith(previous + "\n") ? last.text.slice(previous.length).trim() : last.text;
    }
    return "";
  }

  // ChatGPT virtualizes long chats. The number of rendered replies can stay
  // constant even when the next turn repeats a previous tool call verbatim.
  const CHATGPT_USER = "[data-talvt-turn-state] [data-content-search-unit-key$=':user']";
  function watchChatGPTReply(prompt) {
    const getUsers = () => Array.from(document.querySelectorAll(CHATGPT_USER));
    const key = el => el.getAttribute("data-content-search-unit-key");
    const previous = new Set(getUsers().map(key));
    const prefix = prompt.trim().replace(/\s+/g, " ").slice(0, 100);
    let tracked = Boolean(previous.size);
    let scrolled = false;
    return () => {
      const user = getUsers().at(-1);
      const turn = user?.closest("[data-talvt-turn-state]");
      if (!turn) return tracked ? { text: "", pending: true } : null;
      tracked = true;
      if (previous.has(key(user)) || !user.innerText.trim().replace(/\s+/g, " ").startsWith(prefix)) {
        return { text: "", pending: true };
      }
      const response = turn.querySelector("[data-chatgpt-assistant-response]");
      if (!response) return { text: "", pending: true };
      const body = response.querySelector("[data-markdown-text-style='assistant-message']")
        || response.querySelector("[data-response-body]") || response;
      if (!scrolled && body.getBoundingClientRect().top >= window.innerHeight) {
        body.scrollIntoView({ block: "nearest" });
        scrolled = true;
      }
      return {
        text: isVisible(body) ? extractResponseText(body) : "",
        pending: turn.getAttribute("data-talvt-turn-state") !== "complete",
      };
    };
  }

  function looksLikeCompleteJson(text) {
    const body = (text || "").trim().replace(/^```[\w-]*\s*\n?/, "").replace(/\n?```$/, "").trim();
    if (!/^[[{]/.test(body)) return false;
    try {
      JSON.parse(body);
      return true;
    } catch {
      return false;
    }
  }

  function setNativeInputValue(el, value) {
    el.focus();
    if (el.isContentEditable) {
      try {
        const range = document.createRange();
        range.selectNodeContents(el);
        const sel = window.getSelection();
        if (sel) {
          sel.removeAllRanges();
          sel.addRange(range);
        }
        document.execCommand("insertText", false, value);
      } catch {}
      if (!el.innerText || !el.innerText.includes(value.slice(0, 12))) {
        el.textContent = value;
      }
      el.dispatchEvent(new InputEvent("input", { bubbles: true, data: value, inputType: "insertText" }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) {
      setter.call(el, value);
    } else {
      el.value = value;
    }
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function triggerEnter(el) {
    const opts = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true };
    el.dispatchEvent(new KeyboardEvent("keydown", opts));
    el.dispatchEvent(new KeyboardEvent("keypress", opts));
    el.dispatchEvent(new KeyboardEvent("keyup", opts));
  }

  function readPromptInput(el) {
    return el.isContentEditable ? (el.innerText || el.textContent || "").trim() : (el.value || "").trim();
  }

  function matchesDraft(el, prompt) {
    return readPromptInput(el).replace(/\s+/g, " ") === prompt.trim().replace(/\s+/g, " ");
  }

  function getImageFileInput(adapter, inputEl) {
    for (const selector of adapter?.attachment_input_selectors || []) {
      const input = document.querySelector(selector);
      if (input?.matches("input[type='file']:not([disabled])")) return input;
    }
    const form = inputEl.closest("form");
    const candidates = Array.from(document.querySelectorAll("input[type='file']:not([disabled])"));
    const imageInputs = candidates.filter((input) => /(?:image\/|\.png)/i.test(input.accept));
    if (imageInputs.length === 1) return imageInputs[0];
    const localInputs = form && candidates.filter((input) => form.contains(input) && !input.accept);
    return localInputs?.length === 1 ? localInputs[0] : null;
  }

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // Chrome throttles timers in background tabs (down to one wake-up per minute
  // after ~5 minutes hidden). The service worker sends "bridge_tick" messages
  // while a prompt is pending; they resolve these waiters early.
  const tickWaiters = new Set();
  function wakeTickWaiters() {
    for (const done of [...tickWaiters]) done();
  }
  function waitTick(ms) {
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer);
        tickWaiters.delete(done);
        resolve();
      };
      const timer = setTimeout(done, ms);
      tickWaiters.add(done);
    });
  }
  let activePrompt;

  function bridgeError(reason, message) {
    const err = new Error(message);
    err.rejectReason = reason;
    return err;
  }

  function formatDiagnosticSummary(diag) {
    const p = diag.probes || {};
    return (
      `[diag: stage=${diag.stage} adapter=${diag.adapter_id} reason=${diag.reject_reason}` +
      ` submit=${diag.submit_mode} gen=${diag.saw_generating ? 1 : 0}` +
      ` reply=${diag.saw_reply_node ? 1 : 0} confirmed=${diag.confirmed_submission ? 1 : 0}` +
      ` in=${p.input?.visible ?? 0}/${p.input?.total ?? 0}` +
      ` send=${p.send?.enabled ?? 0}/${p.send?.total ?? 0}` +
      ` resp=${p.response?.visible ?? 0}/${p.response?.total ?? 0}` +
      ` err=${p.error?.visible ?? 0} ${diag.elapsed_ms}ms]`
    );
  }

  async function attachImage(attachment, adapter, inputEl, signal) {
    if (attachment.mime_type !== "image/png" || typeof attachment.base64 !== "string" ||
        !attachment.base64 || attachment.base64.length > 11184812) {
      throw bridgeError("attachment_invalid", "Invalid bridge image attachment.");
    }
    let fileInput = getImageFileInput(adapter, inputEl);
    if (!fileInput) {
      const openAttachments = queryFirstVisible(adapter?.attachment_button_selectors || []);
      if (openAttachments) {
        openAttachments.click();
        const until = Date.now() + 2000;
        while (!fileInput && Date.now() < until && !signal.aborted) {
          await wait(100);
          fileInput = getImageFileInput(adapter, inputEl);
        }
      }
    }
    if (signal.aborted) return;
    if (!fileInput) {
      throw bridgeError(
        "attachment_input_not_found",
        "This chat tab has no usable image upload input. Configure the adapter's attachment selectors, or select a vision API model.",
      );
    }
    const raw = atob(attachment.base64);
    const bytes = Uint8Array.from(raw, (char) => char.charCodeAt(0));
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], "smartcore-screen.png", { type: "image/png" }));
    fileInput.files = transfer.files;
    fileInput.dispatchEvent(new Event("input", { bubbles: true }));
    fileInput.dispatchEvent(new Event("change", { bubbles: true }));

    const readySelectors = adapter?.attachment_ready_selectors || [];
    if (!readySelectors.length) {
      await wait(500);
      return;
    }
    const until = Date.now() + 10000;
    while (!signal.aborted && Date.now() < until) {
      if (queryFirstVisible(readySelectors)) return;
      await wait(150);
    }
    if (!signal.aborted) {
      throw bridgeError("attachment_not_confirmed", "The chat page did not confirm the image attachment.");
    }
  }

  async function runBridgePrompt({ request_id, adapter, prompt, attachment, timeout_ms, tab_url }, signal) {
    const send = (payload) => {
      if (!signal.aborted) void chrome.runtime.sendMessage({ request_id, ...payload }).catch(() => {});
    };
    const promptStartedAt = Date.now();
    const inputSelectors = adapter?.input_selectors || ["textarea", "[contenteditable='true']"];
    const errorSelectors = getErrorSelectors(adapter);
    let stage = "preflight";
    let submitMode = "none";
    let sawGenerating = false;
    let sawReplyNode = false; // a new (possibly still empty) reply container appeared
    let confirmedSubmission = false;
    let inputEl;
    let submitted = false;
    let draftWritten = false;
    try {
      if (tab_url && window.location.origin !== new URL(tab_url).origin) {
        throw bridgeError("origin_mismatch", "The browser tab changed sites before the prompt could be sent.");
      }
      const initialGate = detectHumanGate();
      if (initialGate) {
        send({ type: "prompt_needs_human", message: initialGate });
        return;
      }
      const isGenerating = () => Boolean(queryFirstVisible(adapter?.stop_selectors || []));
      if (isGenerating()) {
        sawGenerating = true;
        throw bridgeError("already_generating", "This tab is already generating a reply. Wait for it to finish.");
      }

      inputEl = queryFirstVisible(inputSelectors);
      if (!inputEl) {
        throw bridgeError("input_not_found", "Could not locate a visible chat prompt input on this tab.");
      }
      if (readPromptInput(inputEl)) {
        throw bridgeError("unsent_draft", "This browser tab has an unsent draft. Send it or clear it before using the bridge.");
      }

      if (attachment) {
        stage = "attach";
        send({ type: "prompt_progress" });
        await attachImage(attachment, adapter, inputEl, signal);
      }
      if (signal.aborted) return;
      // Attaching a file may replace the composer node.
      if (!inputEl.isConnected) {
        inputEl = queryFirstVisible(inputSelectors);
      }
      if (!inputEl || readPromptInput(inputEl) || isGenerating()) {
        if (isGenerating()) sawGenerating = true;
        throw bridgeError("input_changed", "The chat input changed while preparing the request.");
      }

      stage = "compose";
      const selectors = adapter?.response_selectors || [];
      const chatGPTReply = adapter?.id === "chatgpt" ? watchChatGPTReply(prompt) : null;
      const expectsTool = prompt.includes("ALWAYS reply with exactly ONE valid JSON object");
      const errorsBefore = visibleErrors(errorSelectors);
      const baseline = selectors.map((selector) => {
        const entries = readResponseEntries(selector);
        return { texts: entries.map((entry) => entry.text).filter(Boolean), nodes: new Set(entries.map((entry) => entry.el)) };
      });
      setNativeInputValue(inputEl, prompt);
      draftWritten = true;
      let sendBtn;
      const submitUntil = Date.now() + (attachment ? 10000 : 2200);
      do {
        await wait(150);
        if (signal.aborted) return;
        sendBtn = enabledSendButton(adapter?.send_selectors, inputEl);
        if (sendBtn && !sendBtn.disabled && sendBtn.getAttribute("aria-disabled") !== "true") break;
      } while (Date.now() < submitUntil);

      const gate = detectHumanGate();
      if (gate) {
        send({ type: "prompt_needs_human", message: gate });
        return;
      }
      if (!inputEl.isConnected || isGenerating() || !matchesDraft(inputEl, prompt)) {
        if (isGenerating()) sawGenerating = true;
        throw bridgeError("input_changed_before_submit", "The chat input changed before submission.");
      }
      stage = "submit";
      if (sendBtn && sendBtn.isConnected && !sendBtn.disabled && sendBtn.getAttribute("aria-disabled") !== "true") {
        submitMode = "button";
        submitted = true;
        sendBtn.click();
      } else if (!attachment && adapter?.submit_on_enter !== false) {
        submitMode = "enter";
        submitted = true;
        triggerEnter(inputEl);
      } else {
        throw bridgeError("send_button_unavailable", "Could not find an enabled Send button for this request.");
      }
      send({ type: "prompt_progress" });

      stage = "await_reply";
      let emitted = "";
      const startedAt = Date.now();
      let lastChangeAt = startedAt;
      let lastGeneratingAt = 0;
      let lastHeartbeat = startedAt;
      let lastGateCheck = startedAt;
      const maxWait = Math.max(250, Number(timeout_ms) || 120000);
      while (!signal.aborted && Date.now() - startedAt < maxWait) {
        await waitTick(250);
        if (signal.aborted) return;
        let now = Date.now();
        // body.innerText is costly on long chats; checking every 2s is plenty.
        if (now - lastGateCheck >= 2000) {
          lastGateCheck = now;
          const blocked = detectHumanGate();
          if (blocked) {
            send({ type: "prompt_needs_human", message: blocked });
            return;
          }
        }

        const generating = isGenerating();
        confirmedSubmission ||= generating || !inputEl.isConnected || !matchesDraft(inputEl, prompt);
        now = Date.now();
        if (generating) {
          sawGenerating = true;
          lastGeneratingAt = now;
        }
        // Heartbeat even when no stop button is detected (e.g. Gemini "thinking"),
        // so the Studio's per-step timeout only fires if this script is gone.
        if (now - lastHeartbeat >= 5000) {
          lastHeartbeat = now;
          send({ type: "prompt_progress" });
        }

        const currentTurn = chatGPTReply?.();
        if (currentTurn?.text) sawReplyNode = true;
        let latest = currentTurn?.text || "";
        const usingChatGPTTurn = Boolean(latest);
        if (!usingChatGPTTurn) {
          // If watchChatGPTReply returns { text: "", pending: true } without matching
          // :user or rendering text, fall through to adapter.response_selectors.
          for (let i = 0; i < selectors.length; i++) {
            const entries = readResponseEntries(selectors[i]);
            if (!sawReplyNode && entries.some((entry) => !baseline[i].nodes.has(entry.el))) sawReplyNode = true;
            const appended = entries.some(entry => entry.text && !baseline[i].nodes.has(entry.el));
            latest = freshReply(entries, baseline[i], confirmedSubmission || appended, prompt);
            if (latest) break;
          }
        }
        // A lazy code block can show only its language label for several seconds.
        if (expectsTool && usingChatGPTTurn && currentTurn?.pending) latest = "";
        if (expectsTool && (/^json$/i.test(latest) ||
            (/^\{/.test(latest) && !looksLikeCompleteJson(latest)))) {
          latest = "";
        }
        if (!emitted && [...visibleErrors(errorSelectors)].some(text => !errorsBefore.has(text))) {
          throw bridgeError("site_error", "The chat website showed an error after submission. Check the message on that tab and retry once resolved.");
        }
        if (!latest && !confirmedSubmission && !sawReplyNode && now - startedAt >= 6500) {
          throw bridgeError("submission_unconfirmed", "The website did not confirm Send. Check the draft and Send button in that tab.");
        }

        if (latest && latest !== emitted) {
          lastChangeAt = now;
          stage = "streaming";
          if (latest.startsWith(emitted)) {
            send({ type: "prompt_delta", content: latest.slice(emitted.length) });
          } else {
            send({ type: "prompt_replace", content: latest });
          }
          emitted = latest;
          continue;
        }

        if (emitted) {
          const textStableFor = now - lastChangeAt;
          if (usingChatGPTTurn && currentTurn?.pending) continue;
          if (!generating) {
            // Text unchanged and stop button gone: the normal completion path.
            const quietFor = now - Math.max(lastChangeAt, lastGeneratingAt);
            if (quietFor >= (sawGenerating ? 1200 : 3000)) {
              send({ type: "prompt_done", content: emitted });
              return;
            }
          } else if (textStableFor >= (looksLikeCompleteJson(emitted) ? 6000 : 60000)) {
            // The stop indicator can linger (or a stop selector can match a
            // persistent element). A complete JSON tool call that stopped
            // changing is final; anything else gets a much longer grace period.
            send({ type: "prompt_done", content: emitted });
            return;
          }
        } else if (!generating && now - startedAt >= (sawGenerating || sawReplyNode ? 90000 : 45000)) {
          throw bridgeError("no_reply", "No new reply appeared in this browser tab. Check the selected adapter and try again.");
        }
      }
      if (signal.aborted) return;
      if (emitted && Date.now() - lastChangeAt >= 5000) {
        send({ type: "prompt_done", content: emitted });
        return;
      }
      throw bridgeError("timeout", "The browser did not finish its reply before timeout.");
    } catch (error) {
      const baseMessage = String(error?.message || error || "Bridge prompt failed.");
      const diagnostics = {
        stage,
        adapter_id: String(adapter?.id || "custom"),
        url: String(window.location.href || "").split(/[?#]/)[0],
        submit_mode: submitMode,
        saw_generating: sawGenerating,
        saw_reply_node: sawReplyNode,
        confirmed_submission: confirmedSubmission,
        elapsed_ms: Math.max(0, Date.now() - promptStartedAt),
        reject_reason: String(error?.rejectReason || error?.name || "error"),
        probes: {
          input: probeSelectors(inputSelectors),
          send: probeSelectors(adapter?.send_selectors || []),
          response: probeSelectors(adapter?.response_selectors || []),
          stop: probeSelectors(adapter?.stop_selectors || []),
          error: probeSelectors(errorSelectors),
        },
      };
      const summary = formatDiagnosticSummary(diagnostics);
      send({
        type: "prompt_error",
        message: `${baseMessage} ${summary}`,
        diagnostics,
      });
    } finally {
      if (draftWritten && !submitted && inputEl?.isConnected && matchesDraft(inputEl, prompt)) {
        setNativeInputValue(inputEl, "");
      }
    }
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message.type === "bridge_tick") {
      if (activePrompt?.id === message.request_id) wakeTickWaiters();
      return false;
    }

    if (message.type === "bridge_cancel_prompt") {
      if (activePrompt?.id === message.request_id) activePrompt.controller.abort();
      return false;
    }

    if (message.type === "bridge_run_prompt") {
      if (activePrompt) {
        sendResponse({ started: false, message: "A bridge request is already active in this tab." });
        return false;
      }
      const run = { id: message.request_id, controller: new AbortController() };
      activePrompt = run;
      sendResponse({ started: true });
      void runBridgePrompt(message, run.controller.signal).finally(() => {
        if (activePrompt === run) activePrompt = null;
      });
      return false;
    }

    return false;
  });
})();
