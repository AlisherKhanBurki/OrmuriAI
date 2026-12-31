"use strict";
/*
 * Answers the app's requests from data saved on the phone when there is no internet.
 * The rules repeat ormuri/knowledge.py, checker.py and grammar.py; tests/test_offline.py compares the results.
 */
const Offline = (() => {
  const MARKS = /[\u064B-\u065F\u0670\u0610-\u061A\u06D6-\u06ED\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g;
  const WORD = /[\u0620-\u065F\u0670-\u06D3\u06D5-\u06EF\u06FA-\u06FF\u0750-\u077F\u08A0-\u08FF]+/g;
  const CLAUSE_END = /[۔.،,؛;!؟?\n:"“”()[\]]+/;
  const FOLD = { "ي": "ی", "ى": "ی", "ك": "ک", "ہ": "ه", "ھ": "ه", "ە": "ه", "ۂ": "ۀ", "ں": "ن", "ے": "ې", "ݪ": "ل", "گ": "ګ", "ؤ": "و", "أ": "ا" };
  const fold = (s) => (s || "").replace(/\u0647\u0654/g, "ۀ").replace(/[\u06cc\u064a]\u0654/g, "ئ").replace(/\u0648\u0654/g, "ؤ").replace(MARKS, "").replace(/[يىكہھەۂںےݪگؤأ]/g, (c) => FOLD[c]);
  const words = (s) => (s || "").match(WORD) || [];
  const keys = (s) => words(s).map(fold).filter(Boolean);
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const F = (list) => new Set(list.split(" ").map(fold));
  const PAGE = 40;

  function enTokens(text) {
    const out = [];
    for (const w of (text || "").toLowerCase().match(/[a-z]+/g) || []) {
      if (w.length < 2) continue;
      out.push(w);
      for (const [end, rep] of [["ies", "y"], ["sses", "ss"], ["ches", "ch"], ["shes", "sh"], ["s", ""]]) {
        if (w.endsWith(end) && w.length - end.length >= 3 && !w.endsWith("ss")) { out.push(w.slice(0, -end.length) + rep); break; }
      }
    }
    return out;
  }

  /* D is the file written by ormuri/offline.py */
  function engine(D) {
    const count = (k) => own(D.count, k) ? D.count[k] : 0;
    const byWord = new Map(), headwords = new Set(), names = new Set(D.names);
    for (const e of D.entries) {
      for (const variant of e.word.split(/[،,/]/)) {
        const ks = keys(variant), k = ks.join(" ");
        if (!k) continue;
        if (byWord.has(k)) byWord.get(k).push(e); else byWord.set(k, [e]);
        ks.forEach((x) => headwords.add(x));
      }
    }

    /* ---- facts ---- */
    function attested(word) {
      const k = fold(word);
      if (!k || headwords.has(k)) return "dictionary";
      if (own(D.forms, k)) return "form";
      if (count(k) >= 2) return "texts";
      for (const c of D.enclitics) {
        const stem = k.slice(0, -c.length);
        if (k.endsWith(c) && stem.length >= 2 && (headwords.has(stem) || own(D.forms, stem) || count(stem) >= 2)) return "clitic";
      }
      return count(k) ? "texts" : null;
    }
    const SPELL = { "ي": "ی", "ك": "ک", "ہ": "ه", "ے": "ې", "ؤ": "ٶ", "ں": "ن" };
    function spell(w) {
      w = w.replace(/[يكہےؤں]/g, (c) => SPELL[c]);
      const out = [];
      let vowel = true;
      [...w].forEach((ch, i) => {
        const nxt = w[i + 1] || "";
        if (own(D.vowels, ch)) { out.push(D.vowels[ch]); vowel = true; }
        else if (ch === "\u0651" && out.length) out.push(out[out.length - 1]);
        else if (ch === "ٶ") { out.push("ʌw"); vowel = true; }
        else if (own(D.letters, ch)) {
          let s = D.letters[ch];
          if (ch === "ا" && i === 0 && nxt && own(D.vowels, nxt)) s = "";
          let isV = s ? "āəeoīi".includes(s[0]) : true;
          if ("وی".includes(ch) && (i === 0 || (nxt && "اېوۀئی".includes(nxt)))) { s = ch === "و" ? "w" : "y"; isV = false; }
          if (!isV && !vowel && out.length) out.push("ə");
          out.push(s); vowel = isV;
        }
      });
      return out.join("");
    }
    const TAILS = [["وه", "wə"], ["مه", "mə"], ["م", "əm"], ["ت", "ət"], ["ن", "ən"], ["ل", "əl"], ["ر", "ir"], ["ه", "ə"]];
    function ipa(word) {
      const w = word.replace(/\u200f/g, ""), k = fold(w);
      if (own(D.fnIpa, k)) return [D.fnIpa[k], true];
      if (own(D.ipa, w)) return [D.ipa[w], true];
      if (own(D.ipaFold, k)) return [D.ipaFold[k], true];
      for (const [c, sound] of TAILS) {
        if (k.endsWith(c) && k.length - c.length >= 2 && own(D.ipaFold, k.slice(0, -c.length))) return [D.ipaFold[k.slice(0, -c.length)] + "ˈ" + sound, true];
      }
      return [spell(w), false];
    }
    const JOINED = new Set(["م", "ت", "ن", "ل", "ر"]), STOPS = { "۔": ".", "،": ",", "؛": ";", "؟": "?" };
    function transliterate(text) {
      const out = [];
      let exact = true;
      for (const part of text.match(/[^\s۔،؛؟!,.:«»()\-–—/]+|[۔،؛؟!,.:()\-–—/]/g) || []) {
        if (words(part).length) {
          const [s, ok] = ipa(part);
          if (out.length && JOINED.has(fold(part)) && !/[.,;?!]$/.test(out[out.length - 1]) && out[out.length - 1]) out[out.length - 1] += "ˈ" + s;
          else out.push(s);
          exact = exact && ok;
        } else if (out.length) out[out.length - 1] += STOPS[part] || ("!,.:?".includes(part) ? part : " " + part);
      }
      return [out.join(" "), exact];
    }
    const short = (en, n = 60) => {
      const s = (en || "").replace(/^[^\p{L}\p{N}_]+/u, "").split(/[;:.]/)[0].trim();
      if (s.length <= n) return s;
      const cut = s.slice(0, n), at = cut.lastIndexOf(" ");
      return (at < 0 ? cut : cut.slice(0, at)) + "…";
    };
    function gloss(word) {
      const k = fold(word);
      if (own(D.fnEn, k)) return { en: D.fnEn[k], ur: D.fnUr[k] || "", kind: "grammar" };
      if (own(D.forms, k)) return { en: D.forms[k], kind: "verb" };
      const tries = [[k, ""], ...D.enclitics.filter((c) => k.endsWith(c) && k.length - c.length >= 2).map((c) => [k.slice(0, -c.length), c])];
      for (const [cand, tail] of tries) {
        const hits = byWord.get(cand);
        if (hits) {
          const same = hits.filter((e) => e.word === word), exact = same.length ? same : hits, e = exact.find((x) => x.en) || exact[0];
          return { en: short(e.en) + (own(D.clitic, tail) ? ` + ${D.clitic[tail]}` : ""), ur: e.ur.slice(0, 60), kind: e.class, id: e.id };
        }
        if (tail && own(D.forms, cand)) return { en: D.forms[cand] + ` + ${D.clitic[tail] || tail}`, kind: "verb" };
      }
      return { en: "", kind: count(k) ? "text" : "unknown" };
    }
    function annotate(text) {
      const [roman, exact] = transliterate(text);
      return { ormuri: text, roman, roman_exact: exact, words: words(text).map((w) => ({ w, ipa: ipa(w)[0], ...gloss(w) })) };
    }

    /* ---- dictionary ---- */
    let index = null;
    function searchIndex() {
      return index ||= D.entries.map((e) => ({
        e, hw: fold(e.word), head: new Set(enTokens(e.en.split(/[;:.]/)[0])), all: new Set(enTokens(e.en)),
        terms: e.en.split(/[,;:/.]/).map((x) => x.trim().toLowerCase()).filter(Boolean), ur: new Set(keys(e.ur)),
        urTerms: fold(e.ur).split(/[،,/]/).map((x) => x.trim()), plain: e.ipa.toLowerCase().replace(/[^a-zəʌʊ]/g, ""), name: /^(the )?name of/i.test(e.en),
      }));
    }
    function scored(query, cls) {
      const q = (query || "").trim().toLowerCase(), k = fold(q), eks = enTokens(q), arabic = words(q).length > 0, out = [];
      for (const x of searchIndex()) {
        const { e, hw: h } = x;
        if (cls && e.class !== cls) continue;
        let s = 0;
        if (arabic) {
          if (h === k) s = 100;
          else if (x.urTerms.includes(k)) s = 80;
          else if (h.startsWith(k)) s = 50 - Math.min(h.length - k.length, 20);
          else if (x.ur.has(k)) s = 35;
          else if (k.length > 2 && h.includes(k)) s = 20;
        } else if (q) {
          const at = x.terms.includes(q) ? x.terms.indexOf(q) : x.terms.indexOf("to " + q);
          if (at >= 0) s = 90 - Math.min(at, 8) * 4;
          else if (x.head.has(q)) s = 55 - Math.min(x.head.size, 15);
          else if (eks.length && x.head.has(eks[0]) && eks.length <= 2) s = 40 - Math.min(x.head.size, 15);
          else if (x.all.has(q)) s = 15;
          if (x.plain === q) s = Math.max(s, 70);
        }
        if (s) {
          const base = s;
          s += Math.min(count(h), 40) / 5;
          if (e.word.includes(" ")) s -= 4;
          if (x.name) s -= 40;
          if (s > 0) out.push([s, e, base]);
        }
      }
      return out.sort((a, b) => b[0] - a[0] || a[1].id - b[1].id);
    }
    const search = (q, limit, cls) => scored(q, cls).slice(0, limit).map((x) => x[1]);

    let lines = null;
    function usage(word) {
      if (!lines) {
        lines = { rows: [], at: new Map() };
        for (const work of ["stories", "prechaak", "proverbs", "idioms"]) {
          const w = D.texts[work];
          for (const item of w.items) for (let clause of item.text.split(/[۔؟!\n]+/)) {
            clause = clause.replace(/\s+/g, " ").replace(/^[ ‘’“”"'،]+|[ ‘’“”"'،]+$/g, "");
            const ks = keys(clause);
            if (ks.length < 4 || ks.length > 16) continue;
            const n = lines.rows.push({ or: clause, source: `${w.title} · ${item.title}` }) - 1;
            for (const k of new Set(ks)) {
              if (!lines.at.has(k)) lines.at.set(k, []);
              if (lines.at.get(k).length < 60) lines.at.get(k).push(n);
            }
          }
        }
      }
      return (lines.at.get(fold(word)) || []).map((i) => lines.rows[i]).sort((a, b) => Math.abs(a.or.length - 45) - Math.abs(b.or.length - 45)).slice(0, 5);
    }
    const brief = ({ examples, ...e }) => e;
    function dictionary(q) {
      if (q.id != null) {
        const e = /^\d+$/.test(q.id) && D.entries[+q.id];
        return e ? { entry: { ...e, usage: keys(e.word).length === 1 ? usage(e.word.split("،")[0]) : [] } } : null;
      }
      const offset = /^\d+$/.test(q.offset || "") ? +q.offset : 0, cls = q.class || null;
      const hits = (q.q || "").trim() ? search(q.q.slice(0, 100), 400, cls) : D.entries.filter((e) => !cls || e.class === cls);
      return { total: hits.length, offset, entries: hits.slice(offset, offset + PAGE).map(brief) };
    }

    /* ---- library ---- */
    function corpus(q) {
      const works = Object.values(D.texts);
      if ((q.q || "").trim()) {
        const needle = fold(q.q.trim()), hits = [];
        for (const w of works) for (const it of w.items) for (const line of it.text.split("\n")) {
          if (!fold(line).includes(needle)) continue;
          hits.push({ work: w.id, work_title: w.title, item: it.id, title: it.title, line: line.trim().slice(0, 300) });
          if (hits.length >= 60) return { hits, more: true };
        }
        return { hits, more: false };
      }
      if (q.work == null) return D.corpus;
      const w = works.find((x) => x.id === q.work);
      if (!w) return null;
      if (q.item != null) { const it = w.items.find((x) => String(x.id) === q.item); return it ? { work: w.title, ...it } : null; }
      return { ...w, items: w.items.map((i) => ({ id: i.id, title: i.title, size: i.text.length })) };
    }

    /* ---- checker ---- */
    const G = D.grammar, P = G.persons, V = G.verbs;
    const SUBJECT = { [fold("از")]: "1sg", [fold("تُو")]: "2sg", [fold("ماخ")]: "1pl", [fold("تیوس")]: "2pl" };
    const TAM = F("بُو سُو"), CLITICS = new Set(D.clitics), POSTPOS = F("کی لاسته ګیرډ زر نر"), VERBISH = new Set(D.verbish);
    const PRONOUN = new Set([...Object.keys(SUBJECT), ...F("او آ ائ افۀ افا افئ")]), COPULA = new Set(G.copula.present.map(fold));
    const present = new Map(), pastTr = new Map(), imperatives = new Set(), infinitives = new Set();
    const put = (map, k, v) => { if (!map.has(k)) map.set(k, []); map.get(k).push(v); };
    for (const [name, v] of Object.entries(V)) {
      v.imp.forEach((f) => { if (f && !f.includes(" ")) imperatives.add(fold(f)); });
      if (!v.inf.includes(" ")) infinitives.add(fold(v.inf));
      if (v.compound || ["understand", "can"].includes(name)) continue;
      v.present.forEach((f, i) => { if (f) put(present, fold(f), P[i]); });
      if (v.tr && !["say", "see", "want", "hear"].includes(name)) for (const g of ["m", "f", "pl"]) if (v[g]) put(pastTr, fold(v[g]), [name, g]);
    }
    G.copula.present.forEach((f, i) => put(present, fold(f), P[i]));
    const HAVE = new Set(V.have.present.map(fold));
    const show = (k) => byWord.get(k)?.[0].word ?? k;
    const bareNoun = (k) => { const h = byWord.get(k); return !!h && h.every((e) => e.class === "noun"); };
    const isSubject = (x) => own(SUBJECT, x);
    function sameVerb(form, person) {
      const i = P.indexOf(person);
      for (const row of [...Object.values(V).map((v) => v.present), G.copula.present]) if (row.some((x) => fold(x) === form) && row[i]) return row[i];
      return "";
    }
    function distance(a, b) {
      const row = Array.from({ length: b.length + 1 }, (_, i) => i);
      for (let i = 1; i <= a.length; i++) {
        let prev = row[0];
        row[0] = i;
        for (let j = 1; j <= b.length; j++) { const keep = row[j]; row[j] = Math.min(row[j] + 1, row[j - 1] + 1, prev + (a[i - 1] !== b[j - 1])); prev = keep; }
      }
      return row[b.length];
    }
    function near(k) {
      const best = [];
      for (const h of headwords) {
        if (Math.abs(h.length - k.length) > 1 || h[0] !== k[0]) continue;
        const d = distance(h, k);
        if (d <= (k.length < 5 ? 1 : 2)) best.push([d, -count(h), h]);
      }
      return best.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : 1)).slice(0, 4).map((x) => show(x[2]));
    }
    const KA = fold("که"), AW = fold("او"), NAR = fold("نر"), ZAR = fold("زر"), MAK = fold("مک"), TE = fold("ته"), NARE = fold("نره"), NAK = fold("نک"), AZ = fold("از");
    const SUBORDINATE = F("که مک چيو تا");
    function check(text) {
      const errors = [], notes = [];
      const err = (rule, word, message, fix = "") => { if (!errors.some((e) => e.rule === rule && e.word === word && e.message === message && e.fix === fix)) errors.push({ rule, word, message, fix }); };
      const soft = (rule, word, message, fix = "") => notes.push({ rule, word, message, fix });
      for (const w of words(text)) {
        const k = fold(w);
        if (names.has(k) || /^\p{Nd}+$/u.test(k)) continue;
        if (own(D.foreign, k) && !(count(k) > 5)) { err("borrowed", w, `'${w}' is not Ormuri.`, D.foreign[k]); continue; }
        const seen = attested(w);
        if (!seen) err("unknown-word", w, `'${w}' is not in the dictionary or the texts.`, near(k).join(", "));
        else if (seen === "texts" && count(k) === 1) notes.push({ rule: "rare", word: w, message: `'${w}' occurs only once in the texts.` });
      }
      for (const clause of text.split(CLAUSE_END)) for (const part of split(keys(clause))) checkClause(part, err);
      doubtful(keys(text), soft);
      return { errors, notes, ok: !errors.length };
    }
    function split(w) {
      const out = [];
      let cur = [];
      w.forEach((x, i) => {
        const joins = x === KA || (x === AW && i + 1 < w.length && cur.length && (isSubject(w[i + 1]) || VERBISH.has(cur[cur.length - 1])));
        if (joins && cur.length) { out.push(cur); cur = []; } else cur.push(x);
      });
      if (cur.length) out.push(cur);
      return out;
    }
    function checkClause(w, err) {
      if (w.length < 2) return;
      const pairs = w.slice(1).map((b, i) => [w[i], b]);
      for (const [a, b] of pairs) if (a === AZ && POSTPOS.has(b) && b !== NAR && b !== ZAR) err("oblique", a, `Before '${b}' the pronoun takes its oblique form.`, "کُومُن " + b);
      for (let i = 0; i + 2 < w.length; i++) if (w[i] === TE && w[i + 1] === NAR && w[i + 2] === NARE) err("place", "ته نر نره", "'In the house' takes no ته.", "نر نر");
      for (const [a, b] of pairs) {
        if ((a === MAK || b === MAK) && (TAM.has(a) || TAM.has(b))) err("prohibition", "مک", "'Don't' (مک) goes with a command form, without بُو or سُو.");
        if (TAM.has(a) && TAM.has(b) && a !== b) err("tense", "بُو سُو", "A verb takes either بُو or سُو, not both.");
      }
      const tam = w.some((x) => TAM.has(x));
      if (TAM.has(w[0]) && PRONOUN.has(w[1])) err("clitic-position", w[0], "بُو / سُو follow the subject; they do not open the clause.", show(w[1]) + " " + w[0]);
      const end = w.filter((x) => !CLITICS.has(x)), last = end[end.length - 1] || "";
      let subj = isSubject(w[0]) ? w[0] : null;
      if (subj && (POSTPOS.has(w[1]) || w[1] === TE || w.slice(1).some((x) => PRONOUN.has(x)))) subj = null;
      if (subj && present.has(last) && !infinitives.has(last) && (tam || COPULA.has(last))) {
        const person = SUBJECT[subj];
        if (!present.get(last).includes(person) && !imperatives.has(last)) err("agreement", last, `The verb ending does not match the subject '${show(subj)}'.`, sameVerb(last, person));
      }
      w.forEach((x, i) => {
        if (!pastTr.has(x) || i === 0 || tam) return;
        const obj = w.slice(0, i).reverse().find((y) => !CLITICS.has(y) && y !== NAK), forms = pastTr.get(x), gs = new Set(forms.map((f) => f[1]));
        if (!obj || !bareNoun(obj) || (gs.has("m") && gs.has("f"))) return;
        const g = D.gender[obj], v = own(D.votes, obj) ? D.votes[obj] : [0, 0], named = [...new Set(forms.map((f) => f[0]))];
        if (g && !gs.has(g) && !gs.has("pl") && v[0] + v[1] >= 3 && named.every((n) => ["eat", "drink", "do", "give", "find", "take"].includes(n))) {
          err("object-agreement", x, `The past verb agrees with its object; '${show(obj)}' is ${g === "f" ? "feminine" : "masculine"}.`, V[named[0]][g] || "");
        }
      });
    }
    function doubtful(w, soft) {
      for (let i = 0; i < w.length - 2; i++) {
        if (w[i] === NAR && w[i + 2] === NAR && w[i + 1] !== NAR && !CLITICS.has(w[i + 1]) && w[i + 3] !== NAR) soft("place", "نر", "'In' (نر) follows its noun once; it is not put on both sides.", show(w[i + 1]) + " نر");
      }
      const last = w[w.length - 1];
      if (w.length > 2 && isSubject(w[0]) && !present.has(last) && !infinitives.has(last) && bareNoun(last) && w.slice(1, -1).some((x) => present.has(x) || infinitives.has(x))) {
        soft("verb-last", last, "The verb comes last; its object stands before it.");
      }
      if (w.length && present.has(last) && !COPULA.has(last) && !HAVE.has(last) && !imperatives.has(last) && !infinitives.has(last) && !w.some((x) => TAM.has(x) || SUBORDINATE.has(x))) {
        soft("present-marker", last, "A statement about the present needs بُو after the first phrase (سُو for the future).", "بُو … " + show(last));
      }
    }

    /* ---- sentence builder: the choices the app offers ---- */
    const join = (list) => list.filter(Boolean).join(" ");
    const stop = (why) => { throw Object.assign(new Error(why), { cannot: true }); };
    function past(v, person, gender) {
      if (person === "3pl") return v.pl;
      if (person === "1pl") return v.f && v.f + " يېن";
      if (person === "2pl") return v.f && v.f + "ئ";
      const stem = gender === "f" ? v.f : v.m;
      return stem && stem + { "1sg": "م", "2sg": "ې", "3sg": "" }[person];
    }
    function clause(free, clitics, tail) {
      let parts = free.filter(Boolean);
      if (!parts.length) { parts = [tail[0]]; tail = tail.slice(1); }
      return join([parts[0], ...clitics, ...parts.slice(1), ...tail]);
    }
    function sentence(f) {
      const noun = (x) => x?.word ? { word: x.word, gender: D.gender[fold(x.word)] || null, pl: !!x.pl } : null;
      const s = f.subject || {}, np = noun(s), tense = f.tense || "present", object = noun(f.object);
      const person = np ? (np.pl ? "3pl" : "3sg") : s.person;
      if (!P.includes(person)) stop("subject person missing");
      const gender = np ? np.gender : s.gender, neg = f.negative ? "نَک" : "", text = (x) => x.pl ? G.plural[x.word] || x.word : x.word;
      const subject = np ? text(np) : person === "3sg" && gender === "f" ? "آ" : G.pronouns[person];
      const place = f.place?.word && own(G.relation, f.place.rel) ? join([f.place.word, G.relation[f.place.rel]]) : "";
      const time = D.verbs.times[f.time] || "", i = P.indexOf(person), single = ["1sg", "2sg", "3sg"].includes(person);
      if (f.verb === "be") {
        if (tense === "present") return join([subject, time, place, neg, G.copula.present[i]]);
        if (tense === "future") return join([subject, "سُو", time, place, neg, G.copula.subjunctive[i]]);
        if (tense !== "past") stop("tense of 'be'");
        if (single && !gender) stop("past 'be' needs the subject's gender");
        return join([subject, time, place, neg, G.copula[gender === "f" ? "past_f" : "past_m"][i]]);
      }
      const v = own(V, f.verb) ? V[f.verb] : stop("unknown verb");
      let obj = object ? text(object) : "";
      const cut = (form) => { const at = form.lastIndexOf(" "); obj = join([obj, form.slice(0, at)]); return form.slice(at + 1); };
      if (tense === "imperative" || tense === "prohibitive") {
        let form = person === "2sg" ? v.imp[0] : person === "2pl" ? v.imp[1] : null;
        if (!form) stop("no attested command form");
        const no = tense === "prohibitive" ? "مک" : "";
        if (v.compound && no) form = cut(form);
        return join([time, obj, place, no, form]) + "!";
      }
      if (tense === "present" || tense === "future") {
        let form = v.present[i];
        if (!form) stop("this present form is not attested");
        if (f.verb === "have") {
          if (tense !== "present") stop("future of 'have'");
          return join([subject, "يې", time, place, obj, neg, form]);
        }
        if (v.compound || f.verb === "understand") form = cut(form);
        return clause([subject], [tense === "present" ? "بُو" : "سُو"], [time, place, obj, neg, form]);
      }
      if (tense === "past_continuous") return clause([subject], ["بُو"], [time, place, obj, neg, v.inf]);
      if (tense !== "past" && tense !== "past_perfect") stop("tense");
      if (v.tr) {
        let form, agree;
        if (v.compound) { form = cut(v.m); agree = form === "داک" ? "بُک" : "بیوک"; }
        else if (f.verb === "say") { form = "غوېکِن"; agree = ""; }
        else {
          if (!obj) stop("a past transitive verb needs its object, because it agrees with it");
          const g = object.pl ? "pl" : object.gender;
          if (!g) stop(`gender of the object ${object.word} is not settled`);
          form = v[g]; agree = { m: "بیوک", f: "بُک", pl: "بُکِن" }[g];
        }
        if (!form) stop("this past form is not attested");
        const tail = [form, tense === "past_perfect" ? agree : ""], body = [time, place, obj, neg].filter(Boolean);
        return np ? clause([subject], [], [...body, ...tail]) : clause(body.slice(0, 1), [G.agent[person]], [...body.slice(1), ...tail]);
      }
      if (single && !gender) stop("an intransitive past needs the subject's gender");
      let form;
      if (tense === "past_perfect") {
        const stem = gender === "f" || person.endsWith("pl") ? v.f : v.m;
        form = stem && join([stem, G.copula[gender === "f" ? "past_f" : "past_m"][i]]);
      } else form = past(v, person, gender || "m");
      if (!form) stop("this past form is not attested");
      return clause([subject], [f.verb === "go" ? "ال" : ""], [time, place, obj, neg, form]);
    }
    function build(frame) {
      try {
        const text = sentence(frame);
        return { success: true, ...annotate(text), check: check(text) };
      } catch (e) {
        if (e.cannot) return { success: false, error: e.message };
        throw e;
      }
    }

    /* ---- a question typed without internet: the words of it that the dictionary has ---- */
    const SKIP = new Set([...F("کیا کے کی کا کو میں ہے ہیں سے نے اور پر یہ وہ کر کریں کرو کرتے کہتے ہوں گے گا گی مجھے ہم تم آپ لفظ الفاظ زبان ارموڑی ارمڑی اردو پشتو ترجمہ جملہ کیسے کوئی چند عام بتائیں سکھائیں لکھیں سنائیں کل په کې ته د او چې څه څنګه وايي دي ده کلمه کلمې ژبه ارمړي پښتو"),
      ..."a an the of to is are was were be in on at with for from by as that this it do does did how what say said word words sentence ormuri translate english urdu pashto tell me give list some please write you we my your i he she they teach call called mean means meaning and or".split(" ")]);
    function lookUp(text) {
      const clean = text.trim().replace(/[?؟.۔!]+$/, ""), found = new Map();
      const take = (q, n) => scored(q).filter((x) => x[2] >= 74 || (x[2] === 70 && !words(q).length)).slice(0, n).forEach((x) => found.set(x[1].id, x[1]));
      take(clean, 3);
      for (const w of clean.match(/[\p{L}\p{M}]+/gu) || []) if (w.length > 1 && !SKIP.has(w.toLowerCase()) && !SKIP.has(fold(w))) take(w, 2);
      return [...found.values()].slice(0, 10);
    }

    const query = (path) => Object.fromEntries(new URLSearchParams(path.split("?")[1] || ""));
    function answer(path, body) {
      const name = path.split("?")[0], q = query(path);
      if (name === "/api/dictionary") return dictionary(q);
      if (name === "/api/corpus") return corpus(q);
      if (name === "/api/verbs") return q.id == null ? D.verbs : own(D.tables, q.id) ? D.tables[q.id] : null;
      if (name === "/api/books") return D.books;
      if (name === "/api/practice") return D.practice;
      if (name === "/api/status") return D.status;
      if (name === "/api/check") { const text = body.text.trim().slice(0, 2000); return { success: true, ...annotate(text), ...check(text) }; }
      if (name === "/api/build") return build(body.frame);
      return null;
    }
    return { answer, lookUp, version: D.version };
  }

  /* ---- what is saved on the phone ---- */
  const DATA = "ormuri-offline", BOOKS = "ormuri-books", URL_ = "/api/offline";
  const VIEWER = ["/vendor/pdfjs/pdf.min.mjs", "/vendor/pdfjs/pdf.worker.min.mjs"];
  const has = typeof caches !== "undefined";
  let ready = null;
  const load = () => ready ||= (async () => {
    const r = has && await (await caches.open(DATA)).match(URL_);
    return r ? engine(await r.json()) : null;
  })().catch(() => null).then((e) => { if (!e) ready = null; return e; });
  const isSaved = async () => has && !!await (await caches.open(DATA)).match(URL_);
  /* Fetches the copy only if it is missing or older than the server's. */
  let running = null;
  const save = (version) => running ||= (async () => {
    if (!has) throw new Error("this browser cannot save files");
    const box = await caches.open(DATA), old = await box.match(URL_);
    if (old && old.headers.get("X-Offline-Version") === version) return;
    const r = await fetch(URL_, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    await box.put(URL_, r);
    ready = null;
  })().finally(() => { running = null; });
  const bookFile = async (url) => { const r = has && await (await caches.open(BOOKS)).match(url).catch(() => null); return r ? r.blob() : null; };
  async function bookSaved(b) {
    if (!has) return false;
    const box = await caches.open(BOOKS);
    return (await Promise.all(b.parts.map((p) => box.match(p.url)))).every(Boolean);
  }
  /* progress is called with the bytes received so far */
  async function saveBook(b, progress) {
    navigator.storage?.persist?.().catch(() => {});
    const box = await caches.open(BOOKS);
    let got = 0;
    for (const url of [...VIEWER, ...b.parts.map((p) => p.url)]) {
      const count = (n) => { if (!VIEWER.includes(url)) progress(got += n); };
      const old = await box.match(url);
      if (old) { count(+old.headers.get("Content-Length") || 0); continue; }
      const r = await fetch(url, { cache: "no-store" });
      if (!r.ok) throw new Error(r.status);
      const counted = r.body.pipeThrough(new TransformStream({ transform(chunk, out) { count(chunk.length); out.enqueue(chunk); } }));
      await box.put(url, new Response(counted, { headers: r.headers }));
    }
  }
  async function removeBook(b) { const box = await caches.open(BOOKS); await Promise.all(b.parts.map((p) => box.delete(p.url))); }
  return { engine, load, save, isSaved, bookFile, bookSaved, saveBook, removeBook, supported: has };
})();
if (typeof module !== "undefined") module.exports = Offline;
