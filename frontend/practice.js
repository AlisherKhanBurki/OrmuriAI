"use strict";
/* Practice: a few new words as flashcards, then a short quiz about them, as often as the learner likes.
   The words come from data/practice.json; what was learned stays on this device. Uses the helpers of app.js. */
const DAYS = [0, 1, 3, 7, 16, 35, 90]; // a word comes back after so many days, by how often it was remembered
const ROUND = 10;                      // questions in one review
const pr = { course: null, run: null };

const today = () => { const now = new Date(); return Math.floor((now - now.getTimezoneOffset() * 60000) / 86400000); };
/* w: { word: [times remembered, day it is due] }, mine: words added from the dictionary */
const progress = () => ({ w: {}, day: 0, streak: 0, mine: [], ...store.get("ormuri_practice", {}) });
const saveProgress = (p) => store.set("ormuri_practice", p);
const sense = (w) => w.m[LI[lang]] || w.m[1] || w.m[0];
const isLine = (w) => String(w.k).startsWith("x:");
const bare = (s) => s.replace(/[\u064b-\u065f\u0670]/g, "");
const shuffle = (list) => { const a = [...list]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };

async function loadCourse() {
  pr.course ||= await api("/api/practice");
  const mine = progress().mine;
  return mine.length ? [...pr.course.topics, { id: "mine", name: TEXT.myWords, words: mine }] : pr.course.topics;
}
const allWords = (topics) => [...new Map(topics.flatMap((x) => x.words).map((w) => [String(w.k), w])).values()];
const isDue = (p, w) => p.w[w.k] && p.w[w.k][1] <= today();
const fresh = (p, topic) => topic.words.filter((w) => !p.w[w.k]);
/* five at a time, but never a lesson of one or two words at the end of a topic */
const portion = (words) => words.slice(0, words.length <= 7 ? words.length : words.length === 8 ? 4 : 5);
const nextTopic = (p, topics, from) => { const at = Math.max(0, topics.findIndex((x) => x.id === from)); return [...topics.slice(at), ...topics.slice(0, at)].find((x) => fresh(p, x).length); };

/* the words kept from the dictionary */
const isMine = (id) => progress().mine.some((w) => w.k === id);
function toggleMine(e) {
  const p = progress(), first = (s) => (s || "").split(/[،,;:(]/)[0].trim().slice(0, 60);
  if (isMine(e.id)) p.mine = p.mine.filter((w) => w.k !== e.id);
  else p.mine.push({ k: e.id, w: e.word, ipa: e.ipa, m: [first(e.short || e.en) || first(e.ur), first(e.ur) || first(e.en), ""] });
  saveProgress(p);
}

/* ---------- making a lesson ---------- */
const senses = (w) => w.m.map((m) => new Set((m || "").toLowerCase().split(/[،,;()]/).map((x) => x.trim()).filter(Boolean)));
/* two words that could both be the right answer never stand together */
function clash(a, b) {
  if (a.k === b.k || bare(a.w) === bare(b.w) || pr.course.apart.some((p) => p.includes(a.k) && p.includes(b.k))) return true;
  const x = senses(a), y = senses(b);
  return x.some((set, i) => [...set].some((m) => y[i].has(m)));
}
function choices(word, near, all) {
  const found = [word], verb = String(word.k).startsWith("v:");
  const like = all.filter((w) => isLine(w) === isLine(word) && String(w.k).startsWith("v:") === verb);
  for (const w of [...shuffle(near), ...shuffle(like), ...shuffle(all)]) {
    if (found.length === 4) break;
    if (isLine(w) === isLine(word) && !found.some((f) => clash(f, w))) found.push(w);
  }
  return shuffle(found);
}
const gapFor = (w) => { const g = pr.course.gaps.filter((x) => x.k === w.k); return g[Math.floor(Math.random() * g.length)]; };
/* the hidden word inside its sentence, without the marks around it */
const splitGap = (g, word) => {
  let at = 0;
  for (const part of g.or.split(" ")) {
    const m = /^([^\p{L}\p{M}]*)(.*?)([^\p{L}\p{M}]*)$/u.exec(part);
    if (m[2] === word) return [g.or.slice(0, at + m[1].length), g.or.slice(at + m[1].length + word.length)];
    at += part.length + 1;
  }
  return null;
};
const question = (type, w, near, all) => {
  const gap = type === "word" ? gapFor(w) : null, parts = gap && splitGap(gap, w.w);
  return { type: parts ? "gap" : type, w, gap, parts, options: choices(w, near, all) };
};
function pairs(words) {
  const set = [];
  for (const w of words) if (!isLine(w) && set.length < 5 && !set.some((x) => clash(x, w))) set.push(w);
  return set.length < 4 ? [] : [{ type: "match", words: set, left: shuffle(set), right: shuffle(set), done: [] }];
}
function lesson(at, topic, words, learning, topics) {
  const all = allWords(topics), near = topic ? topic.words : words;
  const steps = learning
    ? [...words.map((w) => ({ type: "card", w })), ...shuffle(words).map((w) => question("mean", w, near, all)), ...pairs(shuffle(words)), ...shuffle(words).map((w) => question("word", w, near, all))]
    : [...shuffle(words).map((w, i) => question(i % 2 ? "mean" : "word", w, near, all)), ...pairs(shuffle(words))];
  const left = {};
  for (const s of steps) if (s.options) left[s.w.k] = (left[s.w.k] || 0) + 1;
  return { at, topic: topic?.id, words, learning, steps, left, i: 0, done: 0, goal: steps.length, asked: steps.filter((s) => s.options).length, slips: 0, missed: new Set() };
}
/* a word is put away once its last question is right */
function grade(run, k) {
  const p = progress(), [box, due] = p.w[k] || [0, 0], now = today();
  if (run.missed.has(k) || !box) p.w[k] = [1, now + DAYS[1]];
  else if (due <= now) { const up = Math.min(box + 1, DAYS.length - 1); p.w[k] = [up, now + DAYS[up]]; }
  saveProgress(p);
}
function countDay() {
  const p = progress(), now = today();
  if (p.day !== now) { p.streak = p.day === now - 1 ? p.streak + 1 : 1; p.day = now; saveProgress(p); }
}

/* ---------- pages ---------- */
const openPractice = (hash) => { pr.run = null; if (location.hash === hash) route(); else location.hash = hash; };
const bar = (part, label) => `<span class="meter" role="progressbar" aria-label="${esc(label)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(part * 100)}"><i style="width:${Math.round(part * 100)}%"></i></span>`;
const topicName = (x) => x.name[LI[lang]] || x.name[0];

async function practicePage(id, mode) {
  let topics;
  try { topics = await loadCourse(); } catch (e) { main.innerHTML = `<p>${errorText(e)}</p>`; return; }
  if (!location.hash.startsWith("#practice")) return;
  const topic = topics.find((x) => x.id === id), p = progress();
  if (pr.run?.at === location.hash) return drawStep(topics);
  pr.run = null;
  if (topic && mode === "cards") pr.run = { at: location.hash, topic: id, deck: true, steps: shuffle(topic.words).map((w) => ({ type: "card", w })), i: 0, done: 0, goal: topic.words.length };
  else if (topic && mode === "learn") {
    const words = portion(fresh(p, topic));
    pr.run = words.length ? lesson(location.hash, topic, words, true, topics) : lesson(location.hash, topic, weakest(p, topic.words).slice(0, ROUND), false, topics);
  } else if (id === "review") {
    const known = allWords(topics).filter((w) => p.w[w.k]), due = known.filter((w) => isDue(p, w));
    if (!known.length) return history.replaceState(null, "", "#practice"), route();
    // nothing due: everything learned so far, mixed
    const words = due.length ? due.sort((a, b) => p.w[a.k][1] - p.w[b.k][1]).slice(0, ROUND) : weakest(p, shuffle(known)).slice(0, ROUND * 2);
    pr.run = lesson(location.hash, null, due.length ? words : shuffle(words).slice(0, ROUND), false, topics);
  }
  if (pr.run) return drawStep(topics);
  if (topic) return topicPage(topic, p);
  const known = allWords(topics).filter((w) => p.w[w.k]), due = known.filter((w) => isDue(p, w)).length, next = nextTopic(p, topics, p.last);
  const streak = p.day >= today() - 1 ? p.streak : 0;
  main.innerHTML = `<div class="stack practice"><div class="page-head" style="margin:0"><h1>${t("practice")}</h1><p class="muted">${t("prLead")}</p></div>
    <section class="panel pad now">${next ? `<div><p class="tag">${t(known.length ? "prNext" : "prStart")}</p><h2>${esc(topicName(next))}</h2></div>` : `<div><h2>${t("prAll")}</h2></div>`}
      <div class="row">${next ? `<a class="btn primary" href="#practice/${next.id}/learn" id="golearn">${t("prLearn")}</a>` : ""}${known.length ? `<a class="btn${next ? "" : " primary"}" href="#practice/review" id="goreview">${due ? t("prReview", { n: num(due) }) : t("prMix")}</a>` : ""}</div>
      ${known.length ? `<p class="counts"><span>${t("prKnown")}: <b>${num(known.length)}</b></span><span>${t("prStreak")}: <b>${num(streak)}</b></span></p>` : ""}</section>
    <section><h2 class="sr">${t("prTopics")}</h2><div class="topics">${topics.map((x) => { const n = x.words.length - fresh(p, x).length; return `<a class="panel topic${n === x.words.length ? " full" : ""}" href="#practice/${x.id}"><span class="topic-name">${esc(topicName(x))}</span><span class="topic-count">${n === x.words.length ? I.check : `<bdi dir="ltr">${n} / ${x.words.length}</bdi>`}</span>${bar(n / x.words.length, `${n} / ${x.words.length}`)}</a>`; }).join("")}</div></section>
    <p class="muted small">${t("prOwn")}</p></div>`;
}
const weakest = (p, words) => [...words].sort((a, b) => (p.w[a.k]?.[0] || 0) - (p.w[b.k]?.[0] || 0));

function topicPage(topic, p) {
  const left = fresh(p, topic).length, n = topic.words.length;
  const link = (w) => isLine(w) ? null : String(w.k).startsWith("v:") ? "#grammar/" + w.k.slice(2) : "#dictionary/" + w.k;
  const inside = (w) => `<span class="or" lang="oru" dir="rtl">${esc(w.w)}</span><span class="word-info"><span>${esc(sense(w))}</span><span class="ipa small">${esc(w.ipa)}</span></span><span class="got">${p.w[w.k] ? `${I.check}<span class="sr">${t("prLearned")}</span>` : ""}</span>`;
  main.innerHTML = `<div class="narrow stack practice"><div><div class="topic-head"><a class="btn ghost icon" href="#practice" title="${t("prBack")}" aria-label="${t("prBack")}">${I.back}</a><h1>${esc(topicName(topic))}</h1></div>
      <p class="muted small">${t("prOf", { n: num(n - left), a: num(n) })}</p>${bar((n - left) / n, t("prKnown"))}</div>
    <div class="row"><a class="btn primary" href="#practice/${topic.id}/learn" id="golearn">${t(left ? "prLearn" : "prAgain")}</a><a class="btn" href="#practice/${topic.id}/cards" id="gocards">${t("prCards")}</a></div>
    <ul class="panel word-list${topic.words.some(isLine) ? " lines" : ""}">${topic.words.map((w) => `<li>${link(w) ? `<a href="${link(w)}">${inside(w)}</a>` : `<div>${inside(w)}</div>`}</li>`).join("")}</ul></div>`;
}

/* ---------- one step of a lesson ---------- */
function drawStep(topics) {
  const run = pr.run, step = run.steps[run.i], back = run.topic ? "#practice/" + run.topic : "#practice";
  document.body.classList.add("lesson");
  if (!step) return drawEnd(topics);
  main.innerHTML = `<div class="lesson-box"><div class="lesson-top"><a class="btn ghost icon" href="${back}" id="quit" title="${t("prQuit")}" aria-label="${t("prQuit")}">${I.close}</a>${bar(run.done / run.goal, t("prProgress"))}</div>
    <div class="step" id="step"></div><div class="lesson-foot" id="lfoot"><div id="says" role="status"></div><div class="row" id="moves"></div></div></div>`;
  scrollTo(0, 0);
  const next = () => { run.i++; drawStep(topics); };
  ({ card: drawCard, match: drawMatch }[step.type] || drawQuestion)(step, run, next);
}
const move = (id, label, primary, act) => {
  const b = Object.assign(document.createElement("button"), { type: "button", id, className: "btn" + (primary ? " primary" : ""), textContent: label, onclick: act });
  $("#moves").append(b);
  return b;
};
const wordSize = (w) => isLine(w) ? "line-word" : "big-word";

function drawCard(step, run, next) {
  const w = step.w, g = isLine(w) ? null : gapFor(w), done = () => { run.done++; next(); };
  $("#step").innerHTML = `<h1 class="todo">${t(run.deck ? "prCardDeck" : "prCardNew")}</h1>
    <button type="button" class="panel flash" id="flash" aria-expanded="false"><span class="${wordSize(w)} or" lang="oru" dir="rtl">${esc(w.w)}</span><span class="ipa">${esc(w.ipa)}</span><span class="turn" id="turn">${t("prShow")}</span></button>`;
  const flip = () => {
    const card = $("#flash");
    if (card.getAttribute("aria-expanded") === "true") return;
    card.setAttribute("aria-expanded", "true");
    $("#turn").outerHTML = `<span class="sense">${esc(sense(w))}</span>${g ? `<span class="in-line"><span class="or" lang="oru" dir="rtl">${esc(g.or)}</span><span class="muted">${esc(g.m[LI[lang]])}</span></span>` : ""}`;
    $("#says").textContent = "";
    $("#moves").innerHTML = "";
    if (run.deck) { move("later", t("prLater"), false, () => { run.steps.push({ type: "card", w }); next(); }); move("onward", t("prKnow"), true, done).focus({ preventScroll: true }); }
    else move("onward", t("next"), true, done).focus({ preventScroll: true });
  };
  $("#flash").onclick = flip;
  move("show", t("prShow"), true, flip);
  $("#flash").focus({ preventScroll: true });
}

function drawQuestion(step, run, next) {
  const { type, w, gap, parts, options } = step, ormuri = type !== "mean";
  const blank = `<span class="blank" id="blank"><span class="sr">${t("prBlank")}</span></span>`;
  $("#step").innerHTML = `<h1 class="todo" tabindex="-1" id="todo">${t({ mean: "prMean", word: isLine(w) ? "prLine" : "prWord", gap: "prGap" }[type])}</h1>
    <div class="asked-word">${type === "gap" ? `<p class="line-word or" lang="oru" dir="rtl">${esc(parts[0])}${blank}${esc(parts[1])}</p><p>${esc(gap.m[LI[lang]])}</p>`
      : type === "mean" ? `<p class="${wordSize(w)} or" lang="oru" dir="rtl">${esc(w.w)}</p><p class="ipa">${esc(w.ipa)}</p>` : `<p class="sense">${esc(sense(w))}</p>`}</div>
    <div class="options${isLine(w) ? " long" : ""}" role="group" aria-labelledby="todo">${options.map((o, i) => `<button type="button" data-o="${i}"${ormuri ? ' class="or" lang="oru" dir="rtl"' : ""}>${esc(ormuri ? o.w : sense(o))}</button>`).join("")}</div>`;
  $("#todo").focus({ preventScroll: true });
  $("#step").querySelectorAll("[data-o]").forEach((b) => b.onclick = () => {
    const right = options[b.dataset.o] === w;
    $("#step").querySelectorAll("[data-o]").forEach((x) => { x.disabled = true; if (options[x.dataset.o] === w) x.classList.add("yes"); });
    if (!right) b.classList.add("no");
    if (type === "gap") $("#blank").outerHTML = `<b class="filled">${esc(w.w)}</b>`;
    if (right) { run.done++; if (!--run.left[w.k]) grade(run, w.k); }
    else {
      if (!step.repeated) run.slips++;
      run.missed.add(w.k);
      run.steps.push({ ...step, repeated: true, options: shuffle(options) });
    }
    tell(right, right ? "" : w);
    move("onward", t("prGo"), true, next).focus({ preventScroll: true });
    $("#lfoot").scrollIntoView({ block: "nearest" });
  });
}
function tell(right, w) {
  $("#lfoot").classList.add(right ? "good" : "bad");
  $("#says").innerHTML = right ? `<b>${I.check}${t("prRight")}</b>` : `<b>${t("prWrong")}</b><p><span class="or" lang="oru" dir="rtl">${esc(w.w)}</span> <span class="ipa">${esc(w.ipa)}</span></p><p>${esc(sense(w))}</p>`;
}

function drawMatch(step, run, next) {
  const { words, left, right, done } = step;
  const col = (list, side) => `<div>${list.map((w) => `<button type="button" data-side="${side}" data-k="${esc(w.k)}"${side === "w" ? ' class="or" lang="oru" dir="rtl"' : ""}${done.includes(w.k) ? " disabled" : ""}>${esc(side === "w" ? w.w : sense(w))}</button>`).join("")}</div>`;
  $("#step").innerHTML = `<h1 class="todo" tabindex="-1" id="todo">${t("prMatch")}</h1><div class="match">${col(left, "w")}${col(right, "m")}</div>`;
  $("#todo").focus({ preventScroll: true });
  const over = () => { if (!step.over) { step.over = true; run.done++; } tell(true); move("onward", t("prGo"), true, next).focus({ preventScroll: true }); $("#lfoot").scrollIntoView({ block: "nearest" }); };
  let held = null;
  $("#step").querySelectorAll("[data-k]").forEach((b) => b.onclick = () => {
    const word = words.find((w) => String(w.k) === b.dataset.k);
    const hold = (x) => { held?.setAttribute("aria-pressed", "false"); held = x; x?.setAttribute("aria-pressed", "true"); };
    if (!held || held.dataset.side === b.dataset.side) return hold(held === b ? null : b);
    const other = held;
    hold(null);
    if (other.dataset.k === b.dataset.k) {
      done.push(word.k);
      for (const x of [other, b]) { x.disabled = true; x.classList.add("yes"); }
      if (done.length === words.length) over();
      return;
    }
    run.missed.add(words.find((w) => String(w.k) === (b.dataset.side === "w" ? b : other).dataset.k).k);
    for (const x of [other, b]) { x.classList.add("no"); setTimeout(() => x.classList.remove("no"), 600); }
  });
  if (done.length === words.length) over();
}

function drawEnd(topics) {
  const run = pr.run, topic = topics.find((x) => x.id === run.topic);
  if (!run.over) {
    run.over = true;
    if (!run.deck) countDay();
    if (run.learning) saveProgress({ ...progress(), last: run.topic });
  }
  const p = progress(), next = nextTopic(p, topics, run.topic || p.last);
  const good = run.deck ? t("prDeckDone", { n: num(run.goal) }) : t("prScore", { n: num(run.asked - run.slips), a: num(run.asked) });
  main.innerHTML = `<div class="lesson-box end"><div class="step"><svg class="peak" viewBox="5 61 90 31" aria-hidden="true"><path pathLength="1" d="${RIDGE}" /></svg><h1 id="todo" tabindex="-1">${t("prDone")}</h1><p>${good}</p>
      ${run.deck ? "" : `<ul class="recap">${run.words.map((w) => `<li><span class="or" lang="oru" dir="rtl">${esc(w.w)}</span><span>${esc(sense(w))}</span></li>`).join("")}</ul><p class="counts"><span>${t("prKnown")}: <b>${num(allWords(topics).filter((w) => p.w[w.k]).length)}</b></span><span>${t("prStreak")}: <b>${num(p.streak)}</b></span></p>`}</div>
    <div class="lesson-foot"><div class="row" id="moves"></div></div></div>`;
  scrollTo(0, 0);
  move("home", t("prBack"), false, () => openPractice("#practice"));
  if (run.deck && topic && fresh(p, topic).length) move("onward", t("prLearn"), true, () => openPractice(`#practice/${topic.id}/learn`));
  else if (run.at === "#practice/review" || !next) move("onward", t("prMore"), true, () => openPractice("#practice/review"));
  else move("onward", next.id === run.topic ? t("prMoreNew") : t("prNextTopic", { n: topicName(next) }), true, () => openPractice(`#practice/${next.id}/learn`));
  $("#todo").focus({ preventScroll: true });
}
/* 1 to 4 choose an answer on a keyboard */
document.addEventListener("keydown", (e) => {
  if (!/^[1-4]$/.test(e.key) || e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
  document.querySelector(`.options [data-o="${e.key - 1}"]:not(:disabled)`)?.click();
});
