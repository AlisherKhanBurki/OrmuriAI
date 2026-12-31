"use strict";
/* Ormuri AI interface: five sections behind the URL hash, no framework. The Practice section is in practice.js. */
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), root = document.documentElement;
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};
let lang = "ur"; // default; a language the visitor picks is remembered
try { lang = localStorage.getItem("ormuri_app_lang") || "ur"; } catch { /* private mode */ }
if (!["en", "ur", "ps"].includes(lang)) lang = "ur";
const LI = { en: 0, ur: 1, ps: 2 };
const t = (k, v = {}) => ((TEXT[k] || [k])[LI[lang]] || (TEXT[k] || [k])[0] || k).replace(/\{(\w)\}/g, (_, x) => v[x] ?? "");
const num = (n) => Number(n).toLocaleString("en-US");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
/* In English prose, set runs of Arabic script in the Ormuri face */
const prose = (s) => lang === "en" ? esc(s).replace(/[\u0600-\u06ff\u0750-\u077f]+(?:[\s\u200c]+[\u0600-\u06ff\u0750-\u077f]+)*/g, (m) => `<bdi class="or" lang="oru">${m}</bdi>`).replace(/[«»]/g, "") : esc(s).replace(/«([^»]*)»/g, '<bdi class="or" lang="oru"><b>$1</b></bdi>');
const icon = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const I = {
  practice: icon('<rect x="8" y="3.5" width="12" height="14" rx="2"/><path d="M16 20.5H6a2 2 0 0 1-2-2V8M11.5 10.5l2 2 3.5-4"/>'), close: icon('<path d="M6 6l12 12M18 6 6 18"/>'),
  ask: icon('<path d="M4 5h16v11H9l-5 4z"/>'), dictionary: icon('<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11"/>'),
  grammar: icon('<path d="M4 5h16v14H4zM4 10h16M10 10v9"/>'), check: icon('<path d="M4 12.5l5 5L20 6.5"/>'), library: icon('<path d="M5 4v16M9 4v16M13 4.5l5 15.5"/>'),
  keyboard: icon('<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14.5h8"/>'), copy: icon('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>'),
  share: icon('<path d="M12 15V4M8 7.5 12 4l4 3.5M5 13v6h14v-6"/>'), theme: icon('<circle cx="12" cy="12" r="8"/><path d="M12 4v16a8 8 0 0 0 0-16z" fill="currentColor"/>'), warn: icon('<path d="M12 4 3 20h18zM12 10v4.5M12 17.3v.01"/>'), go: icon('<path d="m9 5 7 7-7 7"/>'), back: icon('<path d="m15 5-7 7 7 7"/>').replace("<svg", '<svg class="flip"'),
};

async function request(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const data = await r.json();
  if (!r.ok && !data.error) throw new Error(r.status);
  if (!r.ok) throw Object.assign(new Error(data.error), { code: data.code, answered: true });
  return data;
}
/* The server answers first. Without internet, or when it takes too long, the copy on the phone does. */
const SLOW = 5000;
let reachable = true, awayUntil = 0;
const saved = async (path, body) => (await Offline.load())?.answer(path, body) ?? null;
async function api(path, body) {
  if (navigator.onLine === false || Date.now() < awayUntil) {
    const a = await saved(path, body);
    if (a) { showNet(); return a; }
  }
  const live = request(path, body);
  let timer;
  const first = await Promise.race([live.then((value) => ({ value }), (error) => ({ error })), new Promise((done) => { timer = setTimeout(done, SLOW, {}); })]);
  clearTimeout(timer);
  if (first.value) { reachable = true; showNet(); return first.value; }
  if (first.error?.answered) throw first.error;
  const a = await saved(path, body);
  if (first.error) { reachable = false; showNet(); }
  if (!a) return live;
  awayUntil = Date.now() + 20000;
  return a;
}
async function showNet() {
  const el = $("#net"), off = navigator.onLine === false || !reachable;
  if (off) el.textContent = t(await Offline.load() ? "netOff" : "e_net");
  el.classList.toggle("hidden", !(navigator.onLine === false || !reachable));
}
addEventListener("offline", showNet);
addEventListener("online", () => { reachable = true; awayUntil = 0; showNet(); });
const errorText = (e) => e?.code === "quota" ? t("e_quota") : e?.code === "model" || e?.code === "server" ? t("e_model") : e?.code === "bad_request" ? e.message : t("e_net");
const params = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null)).toString();

let toastTimer;
function toast(msg, ms = 2600) {
  const el = $("#toast");
  el.textContent = msg; el.classList.add("on");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove("on"), ms);
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); } catch {
    const a = Object.assign(document.createElement("textarea"), { value: text });
    document.body.append(a); a.select(); document.execCommand("copy"); a.remove();
  }
  toast(t("copied"));
}

/* ---------- pieces shared by several sections ---------- */
const sentence = (line) => {
  let rest = line.ormuri, html = "";
  line.words.forEach((w, i) => {
    const at = rest.indexOf(w.w);
    if (at < 0) return;
    html += esc(rest.slice(0, at)) + `<button type="button" class="${w.kind === "unknown" ? "unknown" : ""}" data-word="${esc(JSON.stringify(w))}">${esc(w.w)}</button>`;
    rest = rest.slice(at + w.w.length);
  });
  return `<p class="sentence" lang="oru">${html + esc(rest)}</p><p class="ipa">${esc(line.roman)}</p>`;
};
const issue = (e) => {
  const local = lang !== "en" && TEXT["r_" + e.rule]?.[LI[lang]];
  return `<p>${local ? `<b class="or">${esc(e.word)}</b>: ${esc(local)}` : prose(e.message)}${e.fix ? `${/[.۔]$/.test(e.message) && lang === "en" ? "" : lang === "en" ? "." : "۔"} ${t("suggestion")}: <b class="or">${esc(e.fix)}</b>` : ""}</p>`;
};
const facts = (e) => [e.ipa && `<span class="ipa">${esc(e.ipa)}</span>`, e.gender && `<span>${t(e.gender)}</span>`,
  e.plural && `<span>${t("plural")}: <bdi class="or">${esc(e.plural)}</bdi>${e.plural_source === "rule" ? ` (${t("predicted")})` : ""}</span>`].filter(Boolean).join("");

function closePop() {
  $("#pop").classList.add("hidden");
  document.querySelectorAll('[aria-expanded="true"][data-word]').forEach((b) => b.removeAttribute("aria-expanded"));
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-word]");
  if (!b) { if (!ev.target.closest("#pop")) closePop(); return; }
  const open = b.getAttribute("aria-expanded") === "true";
  closePop();
  if (open) return;
  store.set("ormuri_tapped", 1); $("#taphint")?.remove(); // the hint has done its work
  const w = JSON.parse(b.dataset.word), pop = $("#pop"), r = b.getBoundingClientRect();
  const mean = lang === "en" ? w.en || w.ur : w.ur || w.en;
  pop.innerHTML = `<p class="or">${esc(w.w)}</p><p class="ipa">${esc(w.ipa)}</p><p>${esc(mean) || t(w.kind === "unknown" ? "w_unknown" : "w_text")}</p>${w.id != null ? `<a href="#dictionary/${w.id}">${t("dictionary")}</a>` : ""}`;
  pop.classList.remove("hidden");
  b.setAttribute("aria-expanded", "true");
  const width = pop.offsetWidth;
  pop.style.left = Math.max(12, Math.min(r.left + r.width / 2 - width / 2, document.documentElement.clientWidth - width - 12)) + scrollX + "px";
  const below = r.bottom + pop.offsetHeight + 80 < innerHeight;
  pop.style.top = (below ? r.bottom + 6 : r.top - pop.offsetHeight - 6) + scrollY + "px";
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closePop(); showKeyboard(null); } });

/* ---------- on-screen keyboard ---------- */
const KEYS = ["ض ص ث ق ف غ ع ه خ ح ج چ څ ځ", "ش س ی ي ب ل ا ت ن م ک ګ ړ ڒ", "ظ ط ز ر ذ د پ و ډ ټ ژ ݫ ݭ ں", "آ ؤ ئ ې ے ۀ َ ُ ِ ّ ؟ ، ۔ !"];
const OWN = new Set("څ ځ ڒ ݫ ݭ ې ۀ ړ".split(" "));
let kbTarget = null;
function showKeyboard(target) {
  const kb = $("#keyboard");
  kbTarget = target;
  kb.classList.toggle("hidden", !target);
  document.body.classList.toggle("typing", !!target);
  document.querySelectorAll("[data-kb]").forEach((b) => b.setAttribute("aria-pressed", String(!!target)));
  if (target && !kb.innerHTML) {
    kb.innerHTML = KEYS.map((row) => `<div class="keys">${row.split(" ").map((k) => `<button type="button" tabindex="-1" class="${OWN.has(k) ? "special" : ""}" data-key="${k}">${/[\u064b-\u0652]/.test(k) ? "\u25cc" + k : k}</button>`).join("")}</div>`).join("") +
      `<div class="keys"><button type="button" class="wide" data-key="back" aria-label="Backspace">\u232b</button><button type="button" class="wide" style="flex-grow:8" data-key=" " aria-label="Space"></button><button type="button" class="wide" data-key="close" aria-label="Close">\u2715</button></div>`;
  }
}
$("#keyboard").addEventListener("mousedown", (e) => e.preventDefault());
$("#keyboard").addEventListener("click", (e) => {
  const k = e.target.closest("[data-key]")?.dataset.key, el = kbTarget;
  if (!k || !el) return;
  if (k === "close") return showKeyboard(null);
  let [a, b] = [el.selectionStart, el.selectionEnd];
  if (k === "back" && a === b) a = Math.max(0, a - 1);
  el.setRangeText(k === "back" ? "" : k, a, b, "end");
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const kbButton = (id) => `<button type="button" class="btn ghost icon" data-kb="${id}" aria-pressed="false" title="${t("keyboard")}" aria-label="${t("keyboard")}">${I.keyboard}</button>`;
const finder = (id, hint) => `<div class="finder"><label class="sr" for="${id}">${hint}</label><input class="input" id="${id}" type="search" dir="auto" autocomplete="off" placeholder="${hint}" />${kbButton(id)}</div>`;
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-kb]");
  if (!b) return;
  const el = document.getElementById(b.dataset.kb);
  if (kbTarget === el) return showKeyboard(null);
  showKeyboard(el);
  if (matchMedia("(pointer: fine)").matches) el.focus();
});

/* ---------- Ask ---------- */
const chat = { draft: "", turns: [], abort: null };

function askPage(rest) {
  if (rest) { try { chat.draft = decodeURIComponent(rest); } catch { /* malformed link */ } history.replaceState(null, "", "#ask"); }
  main.innerHTML = `<div class="narrow stack ask" id="askpage"><h1 id="askhead">${t("askTitle")}</h1>
      <form class="panel composer" id="composer"><label class="sr" for="prompt">${t("askPh")}</label>
        <textarea id="prompt" dir="auto" placeholder="${esc(t("askPh"))}" maxlength="2000" rows="1"></textarea>
        <div class="composer-bar">${kbButton("prompt")}<button class="btn primary send" type="submit"></button></div></form>
    <div id="turns" class="stack"></div><div id="starters" class="chips"></div><div id="daily" class="hidden"></div><div id="recent"></div></div>`;
  const box = $("#prompt");
  // the box is one line high and grows with the text (or with a hint that needs two lines)
  // an empty box follows the page, so that the Urdu hint starts on the right; typed text decides for itself
  const grow = () => { box.dir = box.value ? "auto" : lang === "en" ? "ltr" : "rtl"; box.style.height = "auto"; box.style.height = box.scrollHeight + "px"; };
  box.value = chat.draft;
  box.oninput = () => { chat.draft = box.value; grow(); };
  grow(); document.fonts?.ready.then(grow);
  box.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#composer").requestSubmit(); } };
  $("#composer").onsubmit = (e) => { e.preventDefault(); chat.abort ? chat.abort.abort() : ask(box.value); };
  sendLabel(); turns(); starters(); daily();
}
/* The same word for everyone on one day; data/daily.json holds the list. */
const dailyId = () => { const now = new Date(); return info.daily[Math.floor((now - now.getTimezoneOffset() * 60000) / 86400000) % info.daily.length]; };
async function daily() {
  if (!$("#daily") || !info?.daily?.length || chat.turns.length) return;
  const { entry: e } = await api("/api/dictionary?id=" + dailyId()).catch(() => ({})), el = $("#daily");
  if (!e || !el || chat.turns.length) return;
  const first = (s) => (s || "").split(/[،,;]/)[0].trim();
  el.className = "";
  el.innerHTML = `<a class="panel daily" href="#dictionary/${e.id}"><span class="tag">${t("daily")}</span><span class="big" lang="oru">${esc(e.word)}</span><span class="mean">${esc(lang === "en" ? first(e.en) : first(e.ur))}</span><span class="ipa">${esc(e.ipa)}</span>${I.go}</a>`;
}
function sendLabel() { const b = $("#composer .send"); if (b) { b.textContent = t(chat.abort ? "stop" : "send"); b.classList.toggle("primary", !chat.abort); } }
/* earlier versions stored [mode, text] pairs */
const recents = () => store.get("ormuri_recent", []).map((r) => Array.isArray(r) ? r[1] : r).filter((r) => typeof r === "string");
function starters() {
  const el = $("#starters");
  if (!el) return;
  const recent = recents(), examples = EXAMPLES[LI[lang]];
  el.innerHTML = chat.turns.length ? "" : examples.map(([label]) => `<button type="button">${esc(label)}</button>`).join("");
  el.querySelectorAll("button").forEach((b, i) => b.onclick = () => {
    const text = examples[i][1], box = $("#prompt");
    if (!text.endsWith(" ")) return ask(text);
    // "Translate: " waits for the visitor's own words
    if (!box.value.startsWith(text)) box.value = text + box.value;
    box.dispatchEvent(new Event("input")); box.focus();
  });
  $("#recent").innerHTML = recent.length && !chat.abort ? `<details class="recent"><summary>${t("recent")}</summary><ul>${recent.slice(0, 6).map((p) => `<li><button type="button" dir="auto" data-ask>${esc(p)}</button></li>`).join("")}</ul><button type="button" class="link small" id="clear">${t("clear")}</button></details>` : "";
  $("#recent").querySelectorAll("[data-ask]").forEach((b) => b.onclick = () => ask(b.textContent));
  if ($("#clear")) $("#clear").onclick = () => { store.set("ormuri_recent", []); starters(); };
}
/* the mountains of the logo; they draw themselves while an answer is being made */
const RIDGE = "M9 88 27 73 37 80 55 66 69 79 77 73 91 88";
function turnHtml(turn, i) {
  const head = `<h2 class="asked" dir="auto">${esc(turn.prompt)}</h2>`;
  if (turn.stage) {
    return head + `<div class="waiting"><svg viewBox="5 61 90 31" aria-hidden="true"><path d="${RIDGE}" /><path class="run" pathLength="1" d="${RIDGE}" /></svg><p id="stage" role="status">${t("s_" + turn.stage)}</p><p class="muted small slow">${t("slow")}</p></div>`;
  }
  if (turn.error) return head + `<div class="panel pad stack"><p>${esc(turn.error)}</p><p><button class="btn" type="button" data-retry="${i}">${t("again")}</button></p></div>`;
  const r = turn.result, state = r.lines[0]?.status;
  // when every line has the same source, say it once below the answer; doubtful lines are always marked one by one
  const same = state && state !== "flagged" && r.lines.every((l) => l.status === state);
  const hint = r.lines.length && i === chat.turns.length - 1 && !store.get("ormuri_tapped", 0);
  return head + `<article class="panel answer">
    ${r.offline ? `<div class="pad off-note"><p>${esc(r.offline)}</p><button class="btn" type="button" data-retry="${i}">${t("again")}</button></div>` : ""}
    ${r.answer ? `<p class="pad answer-text" dir="auto">${prose(r.answer)}</p>` : ""}
    ${r.input_check?.errors.length ? `<div class="pad"><div class="issues bad" style="margin:0">${r.input_check.errors.map(issue).join("")}</div></div>` : ""}
    ${r.items?.length ? `<ol class="words">${r.items.map((h) => `<li><a href="#${h.verb ? "grammar/" + h.verb : "dictionary/" + h.id}"><span class="or" lang="oru">${esc(h.word)}</span><span class="word-info"><span dir="auto">${esc(h.label)}</span><span class="ipa small">${esc(h.ipa)}</span></span></a>${h.example ? `<div class="word-ex"><p class="or" lang="oru" dir="rtl">${esc(h.example.ormuri)}</p><p class="small" dir="auto">${esc(h.example.translation)}</p></div>` : ""}</li>`).join("")}</ol>` : ""}
    ${r.headwords.length ? `<div class="heads">${r.headwords.map((h) => `<div class="head-row"><div><p>${esc(lang === "en" ? h.short : h.ur || h.short)}</p><div class="facts">${facts(h)}</div><a class="small" href="#dictionary/${h.id}">${t("dictionary")}</a></div><p class="head-word" lang="oru">${esc(h.word)}</p></div>`).join("")}</div>` : ""}
    ${r.lines.length ? `<div>${r.lines.map((l) => `<div class="line">${l.speaker ? `<p class="speaker" dir="auto">${esc(l.speaker)}</p>` : ""}${sentence(l)}
      <div class="line-foot"><p class="meaning" dir="auto">${esc(l.translation)}</p>${same ? "" : `<span class="status ${l.status}">${l.status === "flagged" ? I.warn : I.check}${t("st_" + l.status)}</span>`}</div>
      ${l.issues.length ? `<div class="issues">${l.issues.map(issue).join("")}</div>` : ""}</div>`).join("")}</div>` : ""}
    ${r.notes.length || r.verbs.length || r.note_issues.length ? `<div class="pad">${r.notes.length ? `<h3>${t("notes")}</h3><ul class="notes">${r.notes.map((n) => `<li dir="auto">${prose(n)}</li>`).join("")}</ul>` : ""}
      ${r.verbs.map((v) => `<p style="margin-top:.6rem"><a href="#grammar/${v}">${t("verbTable")}: ${esc(verbName(v))}</a></p>`).join("")}
      ${r.note_issues.length ? `<div class="issues">${r.note_issues.map(issue).join("")}</div>` : ""}</div>` : ""}
    <div class="answer-foot"><span class="foot-note">${same ? `<span class="status">${I.check}${t((r.lines.length > 1 && TEXT["sa_" + state] ? "sa_" : "st_") + state)}</span>` : ""}${hint ? `<span id="taphint">${t("tapHint")}</span>` : ""}${!r.lines.length && r.items?.length && !r.offline ? `<button type="button" class="btn" data-more>${t("moreWords")}</button>` : ""}</span><span class="tools"><button type="button" class="btn ghost icon" data-copy="${i}" title="${t("copy")}" aria-label="${t("copy")}">${I.copy}</button>${navigator.share ? `<button type="button" class="btn ghost icon" data-share="${i}" title="${t("share")}" aria-label="${t("share")}">${I.share}</button>` : ""}</span></div>
  </article>`;
}
const plainText = (r) => [r.prompt, "", r.answer, ...(r.items || []).flatMap((h) => [`${h.word} [${h.ipa}] ${h.label}`, ...(h.example ? [h.example.ormuri, h.example.translation, ""] : [])]), ...r.headwords.map((h) => `${h.word} [${h.ipa}] ${h.short}`), "", ...r.lines.flatMap((l) => [(l.speaker ? l.speaker + ": " : "") + l.ormuri, l.roman, l.translation, ""]), ...r.notes.map((n) => "- " + n)].join("\n").trim();
function turns() {
  const el = $("#turns");
  if (!el) return;
  // once a question is asked, the space belongs to the answer
  $("#askhead").classList.toggle("sr", !!chat.turns.length);
  $("#askpage").classList.toggle("fresh", !chat.turns.length);
  if (chat.turns.length) $("#daily").classList.add("hidden");
  el.innerHTML = chat.turns.map((x, i) => [x, i]).reverse().map(([x, i]) => `<section class="stack" style="gap:.6rem">${turnHtml(x, i)}</section>`).join("");
  el.querySelectorAll("[data-more]").forEach((b, n) => { b.hidden = n > 0; b.onclick = () => ask(t("moreWords")); });
  el.querySelectorAll("[data-copy]").forEach((b) => b.onclick = () => copy(plainText(chat.turns[b.dataset.copy].result)));
  el.querySelectorAll("[data-share]").forEach((b) => b.onclick = () => navigator.share({ text: plainText(chat.turns[b.dataset.share].result) }).catch(() => {}));
  el.querySelectorAll("[data-retry]").forEach((b) => b.onclick = () => { const x = chat.turns.splice(b.dataset.retry, 1)[0]; ask(x.prompt, x.mode); });
}
/* Without internet: the answer saved earlier for the same question, or the words of the question from the dictionary */
async function offlineAnswer(text) {
  const kept = store.get("ormuri_answers", []).find((a) => a.prompt === text && a.lang === lang);
  if (kept) { await loadVerbs().catch(() => {}); return { ...kept.result, offline: t("offKept") }; }
  const words = (await Offline.load())?.lookUp(text);
  if (!words) return null;
  return { prompt: text, answer: "", headwords: [], lines: [], notes: [], verbs: [], note_issues: [], offline: t(words.length ? "offWords" : "offNone"),
    items: words.map((e) => ({ id: e.id, word: e.word, ipa: e.ipa, label: lang === "en" ? e.short || e.ur : e.ur || e.short })) };
}
async function ask(text, mode = "auto") {
  text = text.trim();
  if (!text || chat.abort) return;
  const past = chat.turns.filter((x) => x.result && !x.result.offline).slice(-2).map((x) => x.prompt + (x.result.items?.length ? ` (list shown: ${x.result.items.map((h) => h.label).join(", ")})` : ""));
  const shown = chat.turns.flatMap((x) => !x.result?.offline && x.result?.items?.map((h) => h.id).filter((id) => id != null) || []);
  const turn = { prompt: text, mode, stage: "understand" };
  chat.turns.push(turn); chat.draft = ""; chat.abort = new AbortController();
  if (mode !== "check") store.set("ormuri_recent", [text, ...recents().filter((r) => r !== text)].slice(0, 12));
  showKeyboard(null);
  if (location.hash.split("/")[0] !== "#ask" && location.hash) location.hash = "ask"; else askPage();
  try {
    if (navigator.onLine === false) throw new Error("offline");
    const res = await fetch("/api/ask", { method: "POST", signal: chat.abort.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt: text, mode, language: lang, history: past, shown }) });
    if (!res.ok) throw Object.assign(new Error((await res.json()).error), { code: "bad_request" });
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    for (let buf = ""; ;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += value;
      for (let at; (at = buf.indexOf("\n\n")) >= 0; buf = buf.slice(at + 2)) {
        const [, event, data] = buf.slice(0, at).match(/^event: (\w+)\ndata: (.*)$/s) || [];
        if (!event) continue;
        const d = JSON.parse(data);
        if (event === "stage") {
          turn.stage = d.stage;
          if ($("#stage")) $("#stage").textContent = t("s_" + d.stage); // only the words change, the drawing goes on
          continue;
        }
        else if (event === "error") throw Object.assign(new Error(d.error), { code: d.code });
        else {
          if (d.verbs.length) await loadVerbs().catch(() => {});
          turn.result = d; turn.stage = null;
          store.set("ormuri_answers", [{ prompt: text, lang, result: d }, ...store.get("ormuri_answers", []).filter((a) => a.prompt !== text || a.lang !== lang)].slice(0, 30));
        }
        turns();
      }
    }
    if (!turn.result) throw new Error("incomplete");
  } catch (e) {
    const local = e.name !== "AbortError" && !e.code && await offlineAnswer(text).catch(() => null);
    turn.stage = null;
    if (e.name === "AbortError") chat.turns.splice(chat.turns.indexOf(turn), 1);
    else if (local) turn.result = local;
    else turn.error = errorText(e);
  }
  chat.abort = null;
  sendLabel(); turns(); starters(); daily();
}

/* ---------- Dictionary ---------- */
const dict = { q: "", cls: "", entries: [], total: 0, seq: 0 };
const CLASSES = ["noun", "verb", "adjective", "adverb", "pronoun", "particle", "phrase"];
function dictionaryPage(id) {
  if (!$("#dq")) {
    main.innerHTML = `<div class="finding" id="dtop"><h1>${t("dictTitle")}</h1>${finder("dq", t("dictPh"))}
        <div class="shelf-tabs" id="dc" role="group" aria-label="${t("kind")}">${["", ...CLASSES].map((c) => `<button type="button" data-c="${c}">${t(c ? "c_" + c : "allClasses")}</button>`).join("")}</div></div>
      <div class="split" id="split"><div class="list-side"><p class="muted small" id="dn" role="status"></p><div class="panel list"><ul id="dl"></ul><div id="dm"></div></div></div>
      <div class="detail-side optional"><button class="btn ghost back" type="button" id="dback">${I.back}${t("back")}</button><div class="panel detail pad" id="dd" tabindex="-1"></div></div></div>`;
    $("#dq").value = dict.q;
    let wait;
    $("#dq").oninput = (e) => { clearTimeout(wait); wait = setTimeout(() => { dict.q = e.target.value; if (location.hash !== "#dictionary") location.hash = "dictionary"; loadDict(); }, 200); };
    const press = () => $("#dc").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.c === dict.cls));
    $("#dc").querySelectorAll("button").forEach((b) => b.onclick = () => { dict.cls = b.dataset.c; press(); b.scrollIntoView({ block: "nearest", inline: "center" }); loadDict(); });
    press();
    $("#dback").onclick = () => { location.hash = "dictionary"; };
    loadDict();
  }
  const split = $("#split"), narrow = matchMedia("(max-width: 860px)").matches, wasOpen = split.classList.contains("open");
  if (id && !wasOpen) dict.at = scrollY;
  split.classList.toggle("open", !!id); $("#dtop").classList.toggle("open", !!id);
  document.querySelectorAll("#dl .item").forEach((b) => b.toggleAttribute("aria-current", b.dataset.id === id));
  if (id) return entry(id);
  $("#dd").innerHTML = `<p class="muted">${t("pick")}</p>`;
  if (narrow) { if (wasOpen) scrollTo(0, dict.at || 0); } // back at the place in the list that was left
  else if (info?.daily?.length) entry(String(dailyId()), true);
}
async function loadDict(more = false) {
  const seq = ++dict.seq;
  try {
    const d = await api("/api/dictionary?" + params({ q: dict.q.trim(), class: dict.cls, offset: more ? dict.entries.length : 0 }));
    if (seq !== dict.seq || !$("#dl")) return;
    dict.entries = more ? dict.entries.concat(d.entries) : d.entries;
    dict.total = d.total;
    $("#dn").textContent = dict.q.trim() || dict.cls ? t("entries", { n: num(d.total) }) : "";
    const id = location.hash.split("/")[1];
    $("#dl").innerHTML = dict.entries.map((e) => `<li><button type="button" class="item" data-id="${e.id}" ${String(e.id) === id ? "aria-current" : ""}><span>${esc(lang === "en" ? e.short || e.ur : e.ur || e.short)}</span><span class="muted ipa" style="text-align:start">${esc(e.ipa)}</span><span class="or" lang="oru">${esc(e.word)}</span></button></li>`).join("") || `<li class="empty">${t("noHits")}</li>`;
    $("#dl").querySelectorAll(".item").forEach((b) => b.onclick = () => { location.hash = "dictionary/" + b.dataset.id; });
    $("#dm").innerHTML = dict.entries.length < d.total ? `<button type="button" class="btn ghost" style="width:100%">${t("more")}</button>` : "";
    if ($("#dm button")) $("#dm button").onclick = () => loadDict(true);
  } catch (e) { if ($("#dl")) $("#dl").innerHTML = `<li class="empty">${errorText(e)}</li>`; }
}
/* `today`: the word of the day fills the empty side of a wide screen until a word is chosen */
async function entry(id, today = false) {
  const box = $("#dd");
  try {
    const { entry: e } = await api("/api/dictionary?id=" + encodeURIComponent(id));
    if (location.hash !== (today ? "#dictionary" : "#dictionary/" + id) || !$("#dd")) return;
    const en = `<bdi dir="ltr" lang="en">${esc(e.en)}</bdi>`, ur = `<bdi dir="rtl" lang="ur">${esc(e.ur)}</bdi>`, urFirst = lang !== "en" && e.ur;
    const kind = CLASSES.includes(e.class) ? t("c_" + e.class).replace(/s$/, "") : esc(e.pos); // "Nouns" → "Noun"
    const rows = [urFirst ? e.en && [t("english"), en] : e.ur && [t("urdu"), ur], e.plural && [t("plural"), `<bdi class="or">${esc(e.plural)}</bdi> ${e.plural_source === "rule" ? `<span class="muted small">(${t("predicted")})</span>` : ""}`],
      e.feminine && [t("fem"), `<bdi class="or">${esc(e.feminine)}</bdi>`]].filter(Boolean);
    const about = [kind, e.class === "noun" && (e.gender ? t(e.gender) : `${t("gender")}: ${t("nogender")}`), `${t("seen")}: ${t("times", { n: num(e.count) })}`].filter(Boolean);
    box.innerHTML = `<div class="stack"><div>${today ? `<p class="tag">${t("daily")}</p>` : ""}<div class="entry-head"><h2 class="entry-word" lang="oru">${esc(e.word)}</h2><span class="ipa">${esc(e.ipa)}</span></div><p class="lead">${urFirst ? ur : en}</p><p class="facts">${about.map((x) => `<span>${x}</span>`).join("")}</p>${today ? "" : `<button type="button" class="btn" id="mine" style="margin-top:.75rem">${t(isMine(e.id) ? "mineDrop" : "mineAdd")}</button>`}</div>
      ${rows.length ? `<dl class="dl">${rows.map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join("")}</dl>` : ""}
      ${e.examples.length ? `<div><h3>${t("examples")}</h3>${e.examples.map((x) => `<div class="quote"><p class="or" lang="oru">${esc(x.or)}</p><p class="ipa small">${esc(x.ipa)}</p><p dir="auto">${esc(lang === "en" ? x.en || x.ur : x.ur || x.en)}</p></div>`).join("")}</div>` : ""}
      ${e.usage.length ? `<div><h3>${t("usage")}</h3>${e.usage.map((u) => `<div class="quote"><p class="or" lang="oru">${esc(u.or)}</p></div>`).join("")}</div>` : ""}</div>`;
    if (!today) $("#mine").onclick = () => { toggleMine(e); $("#mine").textContent = t(isMine(e.id) ? "mineDrop" : "mineAdd"); };
    box.scrollTop = 0;
    if (!today && matchMedia("(max-width: 860px)").matches) scrollTo(0, 0);
  } catch (e) { box.innerHTML = `<p>${errorText(e)}</p>`; }
}

/* ---------- Grammar ---------- */
let verbData = null;
const loadVerbs = async () => verbData ||= await api("/api/verbs");
const verbName = (id) => { const v = verbData?.verbs.find((x) => x.id === id); return v && lang !== "en" ? v.ur || v.en : v?.en || id; };
const PERSONS = ["1sg", "2sg", "3sg", "1pl", "2pl", "3pl"];
const form = { subject: "1sg", gender: "m", verb: "eat", tense: "past", object: "bread", plural: false, place: "", rel: "to", time: "", negative: false };
const grammarTabs = () => `<nav class="switch" id="gtabs" aria-label="${t("grammar")}"><a href="#grammar">${t("builder")}</a><a href="#grammar/${form.verb}">${t("verbs")}</a><a href="#check"${current === "check" ? ' aria-current="page"' : ""}>${t("check")}</a></nav>`;
async function grammarPage(id) {
  try { await loadVerbs(); } catch (e) { main.innerHTML = `<p>${errorText(e)}</p>`; return; }
  if (!location.hash.startsWith("#grammar")) return;
  const verb = verbData.verbs.find((v) => v.id === id)?.id || form.verb;
  if (id) form.verb = verb;
  if (!$("#bf")) {
    const vname = (v) => verbName(v.id);
    const opt = (list, cur) => list.map(([v, label]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${esc(label)}</option>`).join("");
    const nouns = verbData.nouns.map((n) => [n.en, `${TEXT["n_" + n.en] ? t("n_" + n.en) : n.en} · ${n.word}`]);
    const pick = (name, label, list) => `<label class="field"><span>${label}</span><select class="select" name="${name}">${opt(list, form[name])}</select></label>`;
    const extra = form.gender === "f" || form.time || form.place || form.plural || form.negative;
    main.innerHTML = `<h1 class="sr">${t("gramTitle")}</h1><div class="stack">
      ${grammarTabs()}
      <section class="panel" id="gbuild" aria-label="${t("builder")}"><div class="line result" id="br" aria-live="polite"></div><div class="pad"><form id="bf"><div class="builder">
        ${pick("subject", t("subject"), [...PERSONS.map((p) => [p, t(p)]), ...nouns.slice(0, 13)])}
        ${pick("verb", t("verb"), verbData.verbs.filter((v) => v.id !== "be").map((v) => [v.id, vname(v)]))}
        ${pick("tense", t("tense"), [["present", t("Present")], ["future", t("Future")], ["past", t("Past")], ["past_continuous", t("past_continuous")], ["past_perfect", t("past_perfect")], ["imperative", t("imperative")], ["prohibitive", t("prohibitive")]])}
        ${pick("object", t("object"), [["", t("none")], ...nouns])}</div>
        <details class="fold" ${extra ? "open" : ""}><summary>${t("options")}</summary><div class="builder">
        ${pick("gender", t("gender"), [["m", t("man")], ["f", t("woman")]])}${pick("time", t("time"), [["", t("none")], ...Object.keys(verbData.times).map((x) => [x, t(x)])])}
        ${pick("place", t("place"), [["", t("none")], ...nouns.filter((n) => verbData.places.includes(n[0]))])}${pick("rel", t("way"), ["to", "in", "from"].map((r) => [r, t(r)]))}
        <label class="tick"><input type="checkbox" name="negative" ${form.negative ? "checked" : ""} /> ${t("negative")}</label><label class="tick"><input type="checkbox" name="plural" ${form.plural ? "checked" : ""} /> ${t("plurObject")}</label></div></details></form></div></section>
      <section class="split" id="gsplit" aria-label="${t("verbs")}"><label class="field verb-select"><span>${t("verb")}</span><select class="select" id="vs">${opt(verbData.verbs.map((v) => [v.id, `${vname(v)} · ${v.infinitive}`]), verb)}</select></label>
      <div class="panel list verb-list"><ul id="vl">${verbData.verbs.map((v) => `<li><button type="button" class="item" data-v="${v.id}"><span>${esc(vname(v))}</span><span class="or" lang="oru">${esc(v.infinitive)}</span></button></li>`).join("")}</ul></div>
      <div class="panel" id="vt" tabindex="-1"></div></section></div>`;
    $("#bf").onchange = () => { const f = $("#bf"); for (const k in form) if (f[k]) form[k] = f[k].type === "checkbox" ? f[k].checked : f[k].value; buildSentence(); };
    main.querySelectorAll("[data-v]").forEach((b) => b.onclick = () => { location.hash = "grammar/" + b.dataset.v; });
    $("#vs").onchange = (e) => { location.hash = "grammar/" + e.target.value; };
  }
  $("#gbuild").classList.toggle("hidden", !!id); $("#gsplit").classList.toggle("hidden", !id);
  const tabs = $("#gtabs").children;
  tabs[id ? 1 : 0].setAttribute("aria-current", "page"); tabs[id ? 0 : 1].removeAttribute("aria-current");
  tabs[1].hash = "grammar/" + verb;
  if (!id) { if ([...$("#bf").verb.options].some((o) => o.value === verb)) $("#bf").verb.value = verb; else form.verb = $("#bf").verb.value; buildSentence(); return; }
  $("#vs").value = verb;
  main.querySelectorAll("[data-v]").forEach((b) => b.toggleAttribute("aria-current", b.dataset.v === verb));
  const list = $("#vl"), mark = list.querySelector("[aria-current]"), top = mark.getBoundingClientRect().top - list.getBoundingClientRect().top;
  if (top < 0 || top > list.clientHeight - mark.offsetHeight) list.scrollTop += top - list.clientHeight / 3; // the chosen verb is in view
  verbTable(verb);
}
async function buildSentence() {
  const noun = (en) => verbData.nouns.find((n) => n.en === en)?.word;
  const cmd = ["imperative", "prohibitive"].includes(form.tense), person = PERSONS.includes(form.subject);
  const f = $("#bf");
  // choices that would change nothing are not shown
  const offer = (el, on) => el.closest("label").classList.toggle("hidden", !on);
  offer(f.gender, person); offer(f.rel, form.place); offer(f.plural, form.object); offer(f.negative, !cmd);
  const frame = { subject: person ? { person: cmd && !form.subject.startsWith("2") ? "2sg" : form.subject, gender: form.gender } : cmd ? { person: "2sg" } : { word: noun(form.subject) },
    verb: form.verb, tense: form.tense, negative: form.negative && !cmd, object: form.object ? { word: noun(form.object), pl: form.plural } : null, time: form.time, place: form.place ? { word: noun(form.place), rel: form.rel } : null };
  try {
    const r = await api("/api/build", { frame });
    if (!$("#br")) return;
    $("#br").innerHTML = r.success ? sentence(r) + (r.check.errors.length ? `<div class="issues">${r.check.errors.map(issue).join("")}</div>` : "") : `<p>${t("cannot")}</p>${lang === "en" ? `<p class="muted small">${prose(r.error[0].toUpperCase() + r.error.slice(1))}.</p>` : ""}`;
  } catch (e) { if ($("#br")) $("#br").innerHTML = `<p>${errorText(e)}</p>`; }
}
/* fades the edge of a wide table until its last column is reached */
function sideways(box) {
  const update = () => box.classList.toggle("more", box.scrollWidth - box.clientWidth - Math.abs(box.scrollLeft) > 8);
  box.onscroll = update; update();
  $("#swipe").classList.toggle("hidden", box.scrollWidth <= box.clientWidth + 1);
}
addEventListener("resize", () => { const box = $("#vt .table-wrap"); if (box) sideways(box); });
async function verbTable(id) {
  try {
    const v = await api("/api/verbs?id=" + encodeURIComponent(id)), el = $("#vt");
    if (!el) return;
    const label = (s) => s.split(" · ").map(t).join(" · ");
    const guess = (rows) => rows.some((r) => r.cells.some((c) => c.text && !c.attested)) ? `<p class="small muted guess-note">${t("guess")}</p>` : "";
    const cell = (c) => c.attested ? esc(c.text) : `<span class="guess">${esc(c.text)}</span>`;
    el.innerHTML = `<div class="pad"><div class="entry-head"><h2 class="entry-word" lang="oru">${esc(v.infinitive)}</h2><span class="ipa">${esc(v.ipa)}</span></div><p class="lead">${esc(lang === "en" ? v.en : v.ur || v.en)}</p>${v.note && lang === "en" ? `<p class="muted small">${prose(v.note)}</p>` : ""}
        <div class="shelf-tabs" id="vtabs" role="group" aria-label="${t("tense")}">${v.rows.map((r, i) => `<button type="button" data-row="${i}">${label(r.label)}</button>`).join("")}</div><div id="vforms" aria-live="polite"></div></div>
      ${v.rows.length > 1 ? `<details class="fold whole"><summary>${t("wholeTable")}</summary><p class="muted small hidden" id="swipe">${t("swipe")}</p>
      <div class="table-wrap" tabindex="0"><table><thead><tr><th></th>${v.rows.map((r) => `<th scope="col">${label(r.label)}</th>`).join("")}</tr></thead><tbody>${PERSONS.map((p, i) => `<tr><th scope="row">${t(p)}</th>${v.rows.map((r) => `<td class="or" lang="oru">${r.cells[i].text ? cell(r.cells[i]) : '<span class="muted">–</span>'}</td>`).join("")}</tr>`).join("")}</tbody></table></div>${guess(v.rows)}</details>` : ""}`;
    const show = (i) => {
      const r = v.rows[i];
      form.shown = r.label;
      $("#vtabs").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", +b.dataset.row === i));
      $("#vforms").innerHTML = `<dl class="forms">${PERSONS.map((p, n) => r.cells[n].text ? `<div><dt>${t(p)}</dt><dd class="or" lang="oru">${cell(r.cells[n])}</dd></div>` : "").join("")}</dl>${guess([r])}`;
    };
    // the same tense stays chosen from verb to verb
    $("#vtabs").querySelectorAll("button").forEach((b) => b.onclick = () => { show(+b.dataset.row); b.scrollIntoView({ block: "nearest", inline: "center" }); });
    show(Math.max(0, v.rows.findIndex((r) => r.label === form.shown)));
    const whole = el.querySelector(".whole");
    if (whole) whole.ontoggle = () => { if (whole.open) sideways(whole.querySelector(".table-wrap")); };
  } catch (e) { if ($("#vt")) $("#vt").innerHTML = `<p class="pad">${errorText(e)}</p>`; }
}

/* ---------- Check ---------- */
let checkText = "";
function checkPage() {
  main.innerHTML = `${grammarTabs()}<div class="narrow stack ask fresh" id="checkpage"><div class="page-head"><h1>${t("checkTitle")}</h1><p class="muted">${t("checkLead")}</p></div>
    <form class="panel composer" id="cf"><label class="sr" for="ct">${t("checkTitle")}</label><textarea class="or" id="ct" dir="rtl" lang="oru" maxlength="2000" rows="1" placeholder="${t("checkPh")}"></textarea>
    <div class="composer-bar">${kbButton("ct")}<button class="btn primary send" type="submit">${t("checkBtn")}</button></div></form><div class="chips one" id="cx"><button type="button">${t("tryExample")}</button></div><div id="cr" aria-live="polite"></div></div>`;
  const box = $("#ct"), grow = () => { box.style.height = "auto"; box.style.height = box.scrollHeight + "px"; };
  box.value = checkText;
  box.oninput = () => { checkText = box.value; grow(); };
  grow(); document.fonts?.ready.then(grow);
  // a sentence with one wrong ending shows what the check does
  $("#cx button").onclick = () => { box.value = "از بُو نوړی خوری"; box.dispatchEvent(new Event("input")); $("#cf").requestSubmit(); };
  box.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#cf").requestSubmit(); } };
  $("#cf").onsubmit = async (e) => {
    e.preventDefault();
    if (!box.value.trim()) return box.focus();
    showKeyboard(null);
    try {
      const r = await api("/api/check", { text: box.value });
      if (!$("#cr")) return;
      $("#checkpage").classList.remove("fresh"); $("#cx").classList.add("hidden");
      $("#cr").innerHTML = `<div class="panel answer"><div class="line">${sentence(r)}${r.errors.length ? `<div class="issues bad">${r.errors.map(issue).join("")}</div>` : `<div class="issues good"><p>${t("checkOk")}</p></div>`}${r.notes.length ? `<div class="issues">${r.notes.map(issue).join("")}</div>` : ""}</div>
        <div class="answer-foot">${store.get("ormuri_tapped", 0) ? "" : `<span id="taphint">${t("tapHint")}</span>`}<button type="button" class="btn" id="cai">${t("fixBtn")}</button></div></div>`;
      $("#cai").onclick = () => ask(box.value, "check");
    } catch (err) { if ($("#cr")) $("#cr").innerHTML = `<div class="panel pad">${esc(errorText(err))}</div>`; }
  };
}

/* ---------- Library ---------- */
const lib = { works: null, books: null, q: "", shelf: "all", zoom: 1, pdf: null, url: "", at: 0, back: false };
const SHELVES = ["ormuri", "learn", "history", "research"];
/* "Name (نام)": the name in the script the reader uses */
const byLine = (b) => { const m = /^(.*?) \((.*)\)$/.exec(b.author); return m ? m[lang === "en" ? 1 : 2] : b.author; };
/* the typed texts carry both names too, and their pages are called "Page 12" in the data */
const ownName = (s) => { const m = /^(.*?) \((.*)\)$/.exec(s); return m && /[\u0600-\u06ff]/.test(m[2]) ? m[lang === "en" ? 1 : 2] : s; };
const partName = (s) => { const m = /^Page (\d+)$/.exec(s); return m ? t("page", { n: m[1] }) : s; };
const bookFacts = (b) => [b.lang.map((l) => t("l_" + l)).join(lang === "en" ? ", " : "، "), b.year, t("pages", { n: num(b.pages) })].filter(Boolean).join(" · ");
const backToShelf = () => `<a class="btn ghost icon" href="#library" title="${t("allWorks")}" aria-label="${t("allWorks")}">${I.back}</a>`;
const booksList = async () => lib.books ||= (await api("/api/books")).books;
async function libraryPage(workId, itemId) {
  const at = location.hash, stale = () => location.hash !== at;
  try {
    if (!workId) {
      await Promise.all([booksList(), lib.works || api("/api/corpus").then((d) => { lib.works = d.works; })]);
      if (stale()) return;
      main.innerHTML = `<div class="finding"><div class="lib-head"><h1>${t("libTitle")}</h1><div class="keep-all small" id="keepall"></div></div>${finder("lq", t("libPh"))}</div><div id="lr"></div>`;
      keepAll();
      const box = $("#lq"); let wait, seq = 0;
      const show = async () => {
        const mine = ++seq;
        if (lib.q.trim().length < 2) {
          const shelfHead = (s, name, about, n) => `<div class="shelf-head"><h2>${t(name)}</h2><button type="button" class="link small" data-all="${s}">${t("seeAll", { n: num(n) })}</button><p class="muted small">${t(about)}</p></div>`;
          const card = (b) => `<a class="book" href="#library/${b.id}"><img src="covers/${b.id}.webp" alt="" loading="lazy" /><span class="book-title"><bdi>${esc(b.title)}</bdi></span><span class="muted small book-sub">${esc(b.subtitle[LI[lang]])}</span><span class="muted small book-by"><bdi>${esc(byLine(b))}</bdi></span><span class="muted small book-facts">${bookFacts(b)}</span><span class="small kept hidden" data-kept="${b.id}">${t("bookKept")}</span></a>`;
          $("#lr").innerHTML = `<div class="shelf-tabs" role="group" aria-label="${t("booksHead")}">${["all", ...SHELVES, "texts"].map((s) => `<button type="button" data-shelf="${s}">${t(s === "all" ? "shelfAll" : s === "texts" ? "textsHead" : "s_" + s)}</button>`).join("")}</div>
            ${SHELVES.map((s) => { const books = lib.books.filter((b) => b.shelf === s); return `<section data-on="${s}">${shelfHead(s, "s_" + s, "sd_" + s, books.length)}<div class="shelf">${books.map(card).join("")}</div></section>`; }).join("")}
            <section data-on="texts">${shelfHead("texts", "textsHead", "textsLead", lib.works.length)}<div class="panel works">${lib.works.map((w) => `<button type="button" class="work" data-w="${w.id}"><span><b><bdi>${esc(ownName(w.title))}</bdi></b><span class="muted small"><bdi>${esc(ownName(w.author))}</bdi></span></span><span class="muted small">${t("parts", { n: num(w.count) })}</span></button>`).join("")}</div></section>`;
          $("#lr").querySelectorAll("[data-w]").forEach((b) => b.onclick = () => { location.hash = "library/" + b.dataset.w; });
          const pick = (s) => {
            lib.shelf = s;
            $("#lr").classList.toggle("glance", s === "all"); // every shelf as one row to look along
            $("#lr").querySelectorAll("[data-shelf]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.shelf === s));
            $("#lr").querySelectorAll("[data-on]").forEach((x) => x.classList.toggle("hidden", s !== "all" && x.dataset.on !== s));
          };
          $("#lr").querySelectorAll("[data-shelf]").forEach((b) => b.onclick = () => { pick(b.dataset.shelf); b.scrollIntoView({ block: "nearest", inline: "center" }); });
          $("#lr").querySelectorAll("[data-all]").forEach((b) => b.onclick = () => { pick(b.dataset.all); scrollTo(0, 0); $(`#lr [data-shelf="${b.dataset.all}"]`).scrollIntoView({ block: "nearest", inline: "center" }); });
          pick(lib.shelf);
          markKept();
          return;
        }
        const r = await api("/api/corpus?" + params({ q: lib.q.trim() }));
        if (mine !== seq || !$("#lr")) return;
        $("#lr").classList.remove("glance");
        $("#lr").innerHTML = `<div class="panel pad">${r.hits.map((h) => `<div class="quote"><p class="or" lang="oru">${esc(h.line)}</p><a class="small" href="#library/${h.work}/${encodeURIComponent(h.item)}"><bdi>${esc(ownName(h.work_title))}</bdi> · <bdi>${esc(partName(h.title))}</bdi></a></div>`).join("") || `<p class="muted">${t("noHits")}</p>`}</div>`;
      };
      box.value = lib.q;
      box.oninput = () => { lib.q = box.value; clearTimeout(wait); wait = setTimeout(() => show().catch((e) => toast(errorText(e))), 250); };
      await show();
      if (lib.back && !stale()) scrollTo(0, lib.at); // back at the shelf that was left
      return;
    }
    const book = (await booksList()).find((b) => b.id === workId);
    if (stale()) return;
    if (book) return await bookPage(book, itemId, stale);
    const w = await api("/api/corpus?" + params({ work: workId }));
    if (stale()) return;
    const i = Math.max(0, w.items.findIndex((x) => String(x.id) === itemId)), item = w.items[i];
    const text = await api("/api/corpus?" + params({ work: workId, item: item.id }));
    if (stale()) return;
    const go = (n) => `#library/${workId}/${encodeURIComponent(w.items[n].id)}`;
    const nav = (where) => `<nav class="reader-nav ${where}" aria-label="${esc(w.title)}">${i ? `<a class="btn" href="${go(i - 1)}">${t("prev")}</a>` : "<span></span>"}<select class="select" aria-label="${t("parts", { n: "" })}">${w.items.map((x, n) => `<option value="${n}" ${n === i ? "selected" : ""}>${esc(partName(x.title))}</option>`).join("")}</select>${i < w.items.length - 1 ? `<a class="btn" href="${go(i + 1)}">${t("next")}</a>` : "<span></span>"}</nav>`;
    main.innerHTML = `<div class="narrow stack"><div class="book-bar">${backToShelf()}<div><h1><bdi>${esc(ownName(w.title))}</bdi></h1><p class="muted small"><bdi>${esc(ownName(w.author))}</bdi></p></div></div>
      ${nav("above")}<article class="panel pad"><h2 class="muted small"><bdi>${esc(partName(item.title))}</bdi></h2><div class="reader" lang="oru">${esc(text.text)}</div></article>${nav("below")}</div>`;
    main.querySelectorAll(".reader-nav select").forEach((s) => { s.onchange = () => { location.hash = go(+s.value).slice(1); }; });
  } catch (e) { if (!stale()) main.innerHTML = `<div class="panel pad">${esc(errorText(e))}</div>`; }
}

/* The original books, one page at a time. pdf.js fetches only the parts of the file a page needs. */
let pdfjs = null;
async function openPdf(url) {
  if (lib.url === url) return lib.pdf;
  pdfjs ||= await import("/vendor/pdfjs/pdf.min.mjs");
  pdfjs.GlobalWorkerOptions.workerSrc = "/vendor/pdfjs/pdf.worker.min.mjs";
  const old = lib.pdf;
  lib.url = url;
  lib.pdf = Offline.bookFile(url).then((file) => file?.arrayBuffer()).then((data) =>
    pdfjs.getDocument({ ...(data ? { data } : { url, disableAutoFetch: true, disableStream: true }), isEvalSupported: false }).promise);
  lib.pdf.catch(() => { if (lib.url === url) lib.url = ""; });
  old?.then((d) => d.destroy()).catch(() => {});
  return lib.pdf;
}
/* opened from the home screen, not in a browser tab */
const isInstalled = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
/* The button that keeps a whole book on the phone. A download goes on while pages are turned. */
const saving = {}, running = {};
const storeBook = (b) => running[b.id] ||= (async () => {
  saving[b.id] = 0; keepBook(b); keepAll();
  store.set("ormuri_removed", store.get("ormuri_removed", []).filter((id) => id !== b.id));
  try {
    await Offline.saveBook(b, (got) => {
      const n = Math.min(99, Math.floor(got / b.bytes * 100));
      if (n !== saving[b.id]) { saving[b.id] = n; keepBook(b); keepAll(); }
    });
  } finally { delete saving[b.id]; delete running[b.id]; keepBook(b); }
})();
/* On the shelf: one button for every book that is not saved yet. Books already finished stay if it is interrupted. */
let all = null;
const markKept = () => lib.books.forEach(async (b) => { const kept = await Offline.bookSaved(b).catch(() => false); $(`[data-kept="${b.id}"]`)?.classList.toggle("hidden", !kept); });
async function keepAll() {
  if (!$("#keepall") || !Offline.supported) return;
  if (all) {
    const n = Math.floor(all.books.reduce((sum, b) => sum + (all.done.has(b.id) ? 100 : saving[b.id] || 0) * b.bytes, 0) / all.books.reduce((sum, b) => sum + b.bytes, 0));
    $("#keepall").innerHTML = `<progress max="100" value="${n}" aria-label="${t("allSave", { n: "" })}"></progress><span>${t("allSaving", { n })}</span>`;
    return;
  }
  const kept = await Promise.all(lib.books.map((b) => Offline.bookSaved(b).catch(() => false)));
  const books = lib.books.filter((_, i) => !kept[i]), el = $("#keepall");
  if (!el || all) return;
  if (!books.length) { el.innerHTML = `<span class="kept">${t("allKept")}</span>`; return; }
  if (navigator.onLine === false) { el.innerHTML = ""; return; }
  el.innerHTML = `<button type="button" class="link">${t("allSave", { n: (books.reduce((sum, b) => sum + b.bytes, 0) / 1048576).toFixed(0) })}</button>`;
  el.querySelector("button").onclick = () => storeAll(books, true);
}
async function storeAll(books, asked) {
  if (all) return;
  all = { books, done: new Set() }; keepAll();
  try { for (const b of books) { await storeBook(b); all.done.add(b.id); keepAll(); markKept(); } toast(t(asked ? "allKept" : "mainKept")); } catch (e) { console.warn(e); if (asked) toast(t("allFail"), 6000); }
  all = null; keepAll();
}
/* The installed app downloads the Ormuri and learning books by itself and goes on at the next start if it was interrupted.
   Books the reader removed stay away. The large history and research scans are only saved when the reader asks for them. */
async function autoBooks() {
  if (all || !isInstalled() || navigator.onLine === false || !Offline.supported) return;
  const removed = store.get("ormuri_removed", []), list = (await booksList()).filter((b) => b.shelf === "ormuri" || b.shelf === "learn");
  const kept = await Promise.all(list.map((b) => Offline.bookSaved(b).catch(() => false)));
  const books = list.filter((b, i) => !kept[i] && !removed.includes(b.id));
  if (!books.length) return;
  if (!store.get("ormuri_books_told", false)) {
    store.set("ormuri_books_told", true);
    toast(t("booksAuto", { n: (books.reduce((sum, b) => sum + b.bytes, 0) / 1048576).toFixed(0) }), 8000);
  }
  await storeAll(books, false);
}
addEventListener("offline", keepAll); addEventListener("online", () => { keepAll(); autoBooks().catch(() => {}); });
async function keepBook(b) {
  const there = () => $("#keep") && Offline.supported && location.hash.split("/")[1] === b.id;
  if (!there()) return;
  if (saving[b.id] != null) { $("#keep").innerHTML = `<span>${t("bookSaving", { n: saving[b.id] })}</span>`; return; }
  const kept = await Offline.bookSaved(b).catch(() => false), el = $("#keep");
  if (!there() || saving[b.id] != null) return;
  if (kept) {
    el.innerHTML = `<span class="kept">${t("bookKept")}</span> · <button type="button" class="link">${t("bookRemove")}</button>`;
    el.querySelector("button").onclick = async () => { store.set("ormuri_removed", [...store.get("ormuri_removed", []), b.id]); await Offline.removeBook(b); keepBook(b); };
    return;
  }
  el.innerHTML = `<button type="button" class="btn">${t("bookSave", { n: (b.bytes / 1048576).toFixed(1) })}</button>`;
  el.querySelector("button").onclick = () => storeBook(b).catch((e) => { console.warn(e); toast(t("bookFail")); });
}
async function bookPage(b, page, stale) {
  const saved = store.get("ormuri_pages", {});
  const n = Math.min(Math.max(parseInt(page || saved[b.id] || b.open || 1, 10) || 1, 1), b.pages);
  store.set("ormuri_pages", { ...saved, [b.id]: n });
  let before = 0, part = b.parts[0], at = 0;
  const groups = b.parts.map((p) => {
    const start = before;
    before += p.pages;
    if (n > start && n <= before) { part = p; at = n - start; }
    const name = p.title[LI[lang]];
    const options = Array.from({ length: p.pages }, (_, i) => `<option value="${start + i + 1}" ${start + i + 1 === n ? "selected" : ""}>${p.first != null ? (p.first + i > 0 ? t("page", { n: p.first + i }) : t("frontPage", { n: i + 1 })) : esc(name) + (p.pages > 1 ? " " + (i + 1) : "")}</option>`).join("");
    return p.first != null && name ? `<optgroup label="${esc(name)}">${options}</optgroup>` : options;
  }).join("");
  const go = (x) => `#library/${b.id}/${x}`;
  const nav = (where) => `<nav class="reader-nav ${where}" aria-label="${esc(b.title)}">${n > 1 ? `<a class="btn" href="${go(n - 1)}">${t("prev")}</a>` : "<span></span>"}<select class="select" aria-label="${t("goPage")}">${groups}</select>${n < b.pages ? `<a class="btn" href="${go(n + 1)}">${t("next")}</a>` : "<span></span>"}</nav>`;
  main.innerHTML = `<div class="narrow stack"><div class="book-bar">${backToShelf()}<h1><bdi>${esc(b.title)}</bdi></h1>
      <span class="zoom"><button type="button" class="btn ghost icon" id="zout" aria-label="${t("zoomOut")}" title="${t("zoomOut")}">−</button><button type="button" class="btn ghost icon" id="zin"aria-label="${t("zoomIn")}" title="${t("zoomIn")}">+</button></span>${n === (b.open || 1) ? `<p class="muted small" style="grid-column:1/-1">${esc(b.subtitle[LI[lang]])}<br><bdi>${esc(byLine(b))}</bdi> · ${bookFacts(b)}</p>` : ""}${b.start && n < b.start ? `<a class="btn to-part" href="${go(b.start)}">${t("ormuriPart")}</a>` : ""}</div>
    ${nav("above")}<div class="sheet" id="sheet" tabindex="0"><p class="muted pad" role="status">${t("loadingPage")}</p></div>
    <div class="small book-tools"><span id="keep"></span><a href="${part.url}" target="_blank" rel="noopener">${t("openFile")}</a></div>${nav("below")}</div>`;
  keepBook(b);
  main.querySelectorAll(".reader-nav select").forEach((s) => { s.onchange = () => { location.hash = go(s.value).slice(1); }; });
  const sheet = $("#sheet"), label = `${b.title}, ${n} / ${b.pages}`;
  let job = 0;
  const draw = async () => {
    const mine = ++job, width = Math.max(200, sheet.clientWidth) * lib.zoom;
    $("#zout").disabled = lib.zoom <= 1; $("#zin").disabled = lib.zoom >= 3;
    let el;
    if (part.type === "image") {
      const file = await Offline.bookFile(part.url), src = file ? URL.createObjectURL(file) : part.url;
      el = Object.assign(new Image(), { src, alt: label });
      await el.decode();
    } else {
      const doc = await openPdf(part.url), pg = await doc.getPage(at);
      const size = pg.getViewport({ scale: 1 }), fit = width / size.width;
      const sharp = Math.min(devicePixelRatio || 1, Math.sqrt(14e6 / (width * size.height * fit)));
      const view = pg.getViewport({ scale: fit * sharp });
      el = document.createElement("canvas");
      el.width = Math.floor(view.width); el.height = Math.floor(view.height);
      el.setAttribute("role", "img"); el.setAttribute("aria-label", label);
      await pg.render({ canvasContext: el.getContext("2d"), viewport: view }).promise;
    }
    if (stale() || mine !== job) return;
    el.style.width = width + "px";
    const old = sheet.querySelector("canvas, img") ? (sheet.scrollLeft + sheet.clientWidth / 2) / sheet.scrollWidth : null;
    sheet.replaceChildren(el);
    // Ormuri pages begin at the right; when zooming, keep the same spot in view
    sheet.scrollLeft = old === null || sheet.scrollWidth <= sheet.clientWidth ? (b.ltr ? 0 : sheet.scrollWidth) : lib.lastZoom === 1 && !b.ltr ? sheet.scrollWidth : old * sheet.scrollWidth - sheet.clientWidth / 2;
    lib.lastZoom = lib.zoom;
  };
  const show = () => draw().catch((e) => { console.warn(e); if (!stale()) sheet.innerHTML = `<p class="pad">${t(navigator.onLine === false || !reachable ? "bookOff" : "e_net")}</p>`; });
  const zoom = (by) => { lib.zoom = Math.min(3, Math.max(1, lib.zoom + by)); show(); };
  $("#zin").onclick = () => zoom(.5); $("#zout").onclick = () => zoom(-.5);
  await show();
}

/* ---------- About ---------- */
const CONTACT = { email: "burkialisher5@gmail.com", facebook: "https://www.facebook.com/alisherkhan.burki/", linkedin: "https://www.linkedin.com/in/ali-sher-khan-7024082b3" };
const logo = (color, d) => `<svg class="logo" viewBox="0 0 24 24" aria-hidden="true" style="fill:${color};stroke:none"><path d="${d}"/></svg>`;
const LOGOS = {
  email: logo("#ea4335", "M24 5.457v13.909c0 .904-.732 1.636-1.636 1.636h-3.819V11.73L12 16.64l-6.545-4.91v9.273H1.636A1.636 1.636 0 0 1 0 19.366V5.457c0-2.023 2.309-3.178 3.927-1.964L5.455 4.64 12 9.548l6.545-4.91 1.528-1.145C21.69 2.28 24 3.434 24 5.457z"),
  facebook: logo("#0866ff", "M24 12.073c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.99 4.388 10.954 10.125 11.854v-8.385H7.078v-3.47h3.047V9.43c0-3.007 1.792-4.669 4.533-4.669 1.312 0 2.686.235 2.686.235v2.953H15.83c-1.491 0-1.956.925-1.956 1.874v2.25h3.328l-.532 3.47h-2.796v8.385C19.612 23.027 24 18.062 24 12.073z"),
  linkedin: logo("#0a66c2", "M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433c-1.144 0-2.063-.926-2.063-2.065 0-1.138.92-2.063 2.063-2.063 1.14 0 2.064.925 2.064 2.063 0 1.139-.925 2.065-2.064 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"),
};
function contactPage() {
  const row = (key, href, shown) => `<a class="contact" href="${href}"${key === "email" ? "" : ' target="_blank" rel="noopener"'}>${LOGOS[key]}<span><b>${t(key)}</b><span class="muted small"><bdi>${shown}</bdi></span></span></a>`;
  const plain = (url) => url.replace("https://www.", "").replace(/\/$/, "");
  main.innerHTML = `<div class="narrow stack"><div class="page-head" style="margin:0"><h1>${t("contact")}</h1><p>${t("contactText")}</p></div>
    <div class="panel contacts">${row("email", `mailto:${CONTACT.email}?subject=Ormuri%20AI`, CONTACT.email)}${row("facebook", CONTACT.facebook, plain(CONTACT.facebook))}${row("linkedin", CONTACT.linkedin, plain(CONTACT.linkedin))}</div></div>`;
}
let info = null;
function aboutPage() {
  const iban = "PK62ASCM0001143230003241";
  main.innerHTML = `<div class="narrow stack"><div class="page-head" style="margin:0"><h1>${t("about")}</h1><p>${t("aboutLead")}</p>${info ? `<p class="muted small">${t("foot", { e: num(info.entries), v: info.verbs, t: info.works, b: info.books })}</p>` : ""}</div>
    <section class="panel pad stack"><h2>${t("how")}</h2><p>${t("howText", { w: info ? num(info.running_words) : "200,000+" })}</p></section>
    <section class="panel pad stack"><h2>${t("support")}</h2><p>${t("supportText")}</p><dl class="dl"><dt>${t("bank")}</dt><dd>Askari Bank Limited (ASCM)</dd><dt>${t("account")}</dt><dd>ALI SHER KHAN BURKI</dd></dl><p class="iban">${iban.match(/.{1,4}/g).join(" ")}</p><p><button type="button" class="btn primary" id="iban">${I.copy}${t("copyIban")}</button></p></section></div>`;
  $("#iban").onclick = () => copy(iban);
}

/* ---------- shell ---------- */
const PAGES = { ask: askPage, practice: practicePage, dictionary: dictionaryPage, grammar: grammarPage, check: checkPage, library: libraryPage, about: aboutPage, contact: contactPage };
let current = "", lastHash = "";
function markTab() {
  const tab = "#" + (current === "check" ? "grammar" : current); // the check is a part of grammar
  document.querySelectorAll("#tabs a").forEach((a) => a.hash === tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
}
function route() {
  const [page, ...rest] = location.hash.slice(1).split("/");
  const name = PAGES[page] ? page : "ask", same = name === current && ["dictionary", "grammar"].includes(name);
  closePop(); showKeyboard(null); document.body.classList.remove("lesson");
  if (lastHash === "#library") lib.at = scrollY;
  lib.back = lastHash.startsWith("#library/") && location.hash === "#library";
  lastHash = location.hash;
  document.title = `${t(name)} · Ormuri AI`;
  current = name;
  markTab();
  if (!same) { main.innerHTML = ""; scrollTo(0, 0); }
  PAGES[name](...rest.map((x) => name === "ask" ? x : decodeURIComponent(x)));
}
function shell() {
  root.lang = lang; root.dir = lang === "en" ? "ltr" : "rtl";
  document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
  $("#lang").value = lang; showNet();
  $("#theme").innerHTML = I.theme; $("#theme").title = t("theme"); $("#theme").setAttribute("aria-label", t("theme"));
  $("#tabs").innerHTML = ["ask", "practice", "dictionary", "grammar", "library"].map((p) => `<a href="#${p}">${I[p]}<span>${t(p)}</span></a>`).join("");
  $("#foot").innerHTML = `<a href="#about">${t("about")}</a><a href="#contact">${t("contact")}</a>`;
}
$("#lang").onchange = (e) => { lang = e.target.value; try { localStorage.setItem("ormuri_app_lang", lang); } catch { /* private mode */ } current = ""; main.innerHTML = ""; shell(); route(); };
$("#theme").onclick = () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("ormuri_theme", root.dataset.theme); } catch { /* private mode */ }
};
let installer = null;
const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) && !navigator.standalone;
if (ios) $("#install").classList.remove("hidden");
addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installer = e; $("#install").classList.remove("hidden"); });
/* sw.js saves the words, texts and rules while the app is being installed. This fills in a copy that is missing or out of date,
   and tells the reader once, after the app was put on the phone. */
async function keepApp(tell) {
  try {
    if (tell && !await Offline.isSaved()) toast(t("offSaving"), 60000);
    if (navigator.serviceWorker) await Promise.race([navigator.serviceWorker.ready, new Promise((done) => setTimeout(done, 20000))]);
    await Offline.save((info || await request("/api/status")).offline_version);
    if (tell) {
      navigator.storage?.persist?.().catch(() => {});
      store.set("ormuri_told", true);
      toast(t("offReady"), 5000);
    }
  } catch (e) { console.warn("offline copy:", e); if (tell) toast(t("offFail"), 5000); }
  autoBooks().catch((e) => console.warn("books:", e));
}
addEventListener("appinstalled", () => { $("#install").classList.add("hidden"); keepApp(true); });
$("#install").onclick = () => { if (installer) { installer.prompt(); installer = null; $("#install").classList.add("hidden"); } else toast(t("installIos")); };

const open = new URLSearchParams(location.search).get("open");
if (open) history.replaceState(null, "", "/" + ({ lexicon: "#dictionary", corpus: "#library" }[open] || ""));
shell(); route();
addEventListener("hashchange", route);
api("/api/status").then((d) => {
  info = d; shell(); markTab(); if (current === "about") aboutPage(); if (current === "ask") daily(); if (location.hash === "#dictionary") dictionaryPage();
  if (navigator.onLine !== false && reachable) keepApp(isInstalled() && !store.get("ormuri_told", false));
}).catch(() => {});
if ("serviceWorker" in navigator && location.protocol !== "file:") navigator.serviceWorker.register("/sw.js").catch(() => {});
