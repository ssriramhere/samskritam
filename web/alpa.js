// Alpa in the browser: Sanskrit speech made on the reader's device.
//
// Alpa (alpa.blog, huggingface.co/77ethers/alpa) is a small Sanskrit text-to-speech
// model by Ekansh Srivastva, Apache-2.0. `phonemize` below is a JavaScript port of Alpa's text reader,
// alpa/text.py (front end version 2), for Devanagari text: it gives the same symbols,
// ids and syllable weights as the Python, which scripts/check_alpa_js.mjs confirms
// over every verse in the Library. `Alpa.speak` runs the ONNX model with ONNX Runtime
// Web and times each word from the frames the model gives each sound.
(function (root) {
  "use strict";
  const PAD = "<pad>", BOS = "<bos>", EOS = "<eos>", SP = "<sp>", UNK = "<unk>";
  const DANDA = "|", DOUBLE_DANDA = "||", YATI = "<yati>";
  const SPECIALS = [PAD, BOS, EOS, SP, UNK], PUNCTUATION = [",", "?", "!", DANDA, DOUBLE_DANDA, YATI];
  const VOWELS = ["a", "A", "i", "I", "u", "U", "f", "e", "E", "o", "O"];
  const CONSONANTS = ["k", "g", "N", "c", "j", "Y", "w", "q", "R", "t", "d", "n", "p", "b", "m", "y", "r", "l", "v", "S", "z", "s", "h"];
  const PHONES = [...VOWELS, ...CONSONANTS, "M", "H"];
  const SYMBOLS = [...SPECIALS, ...PUNCTUATION, ...PHONES];
  const ID = Object.fromEntries(SYMBOLS.map((s, i) => [s, i]));
  const PHONE_SET = new Set(PHONES), VOWEL_SET = new Set(VOWELS);
  const zip = (a, b) => Object.fromEntries([...a].map((c, i) => [c, b[i]]));
  const INDEPENDENT = zip("अआइईउऊऋॠऌॡएऐओऔ", "aAiIuUfFxXeEoO");
  const SIGNS = zip("ािीुूृॄॢॣेैोौ", "AiIuUfFxXeEoO");
  const CONS = zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ", "kKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzshl");
  const VIRAMA = "्", NUKTA = "़", AVAGRAHA = "ऽ", OM = "ॐ";
  const NASALISED = new Set("ंँ"), VISARGAS = new Set(["ः", "ᳵ", "ᳶ"]);
  const UNSPOKEN = new Set(["॑", "॒", "​", "‌", "‍"]);
  const READABLE = new Set([...Object.keys(INDEPENDENT), ...Object.keys(SIGNS), ...Object.keys(CONS), ...NASALISED, ...VISARGAS, VIRAMA, NUKTA, AVAGRAHA, OM, " "]);
  const VOWEL_FINAL = [...Object.keys(INDEPENDENT), ...Object.keys(SIGNS), ...Object.keys(CONS)].join("");
  const RAW_VOWELS = new Set("aAiIuUfFxXeEoO"), LONG = new Set("AIUFXeEoO");
  const WRITTEN_AS = { F: ["f"], x: ["l", "f"], X: ["l", "f"], ...Object.fromEntries([..."KGCJWQTDPB"].map((a, i) => [a, ["kgcjwqtdpb"[i], "h"]])) };
  const CLASS_NASAL = {};
  [["kKgGN", "N"], ["cCjJY", "Y"], ["wWqQR", "R"], ["tTdDn", "n"], ["pPbBm", "m"]].forEach(([cs, n]) => [...cs].forEach(c => (CLASS_NASAL[c] = n)));
  const MARKS = { "।": DANDA, "|": DANDA, ".": DANDA, "॥": DOUBLE_DANDA, ",": ",", ";": ",", "…": ",", "–": ",", "—": ",", "?": "?", "!": "!" };
  const QUOTES = new RegExp("[" + "'\"`´‘’‚‛“”„‟«»‹›" + "]", "g");
  const DIGITS = "0-9०-९";
  const VERSE_NUMBER = new RegExp(`([।॥])\\s*[${DIGITS}]+(?:\\s*[/.\\-]\\s*[${DIGITS}]+)*\\s*(?=[।॥]|$)`, "g");
  const esc = s => s.replace(/[\\\]\[^-]/g, "\\$&");
  const PIECE = new RegExp("\\s+|([" + esc(Object.keys(MARKS).join("")) + "])", "u");

  function normalize(text) {
    text = text.normalize("NFC");
    text = text.replace(new RegExp(`(?<=[${VOWEL_FINAL}]):-?`, "g"), "ः");
    text = text.split("।।").join("॥").split("||").join("॥");
    text = text.replace(/\([^)]*\)/g, " ");
    text = text.replace(VERSE_NUMBER, "$1");
    text = text.replace(/\s-+\s/g, " , ").split("-").join("");
    text = text.replace(/[:()]/g, " , ");
    return text.replace(QUOTES, "").replace(/\s+/g, " ").trim();
  }

  function wordPhones(word) {
    const phones = []; let open = false, stray = "";
    for (const ch of word + " ") {
      if (UNSPOKEN.has(ch)) continue;
      if (!READABLE.has(ch)) {
        if (open) { phones.push("a"); open = false; }
        if (!stray) phones.push(UNK);
        stray += ch; continue;
      }
      stray = "";
      if (ch === VIRAMA) open = false;
      else if (ch === NUKTA) { /* read as the base consonant */ }
      else if (SIGNS[ch]) { phones.push(SIGNS[ch]); open = false; }
      else {
        if (open) phones.push("a");
        open = ch in CONS;
        if (open) phones.push(CONS[ch]);
        else if (INDEPENDENT[ch]) phones.push(INDEPENDENT[ch]);
        else if (NASALISED.has(ch)) phones.push("M");
        else if (VISARGAS.has(ch)) phones.push("H");
        else if (ch === OM) phones.push("o", "m");
      }
    }
    return phones;
  }

  function pronounce(pieces) {
    pieces.forEach((ph, idx) => {
      if (typeof ph === "string") return;
      ph.forEach((p, i) => {
        if (p !== "M") return;
        if (i + 1 < ph.length) ph[i] = CLASS_NASAL[ph[i + 1]] || "M";
        else if (idx + 1 === pieces.length || typeof pieces[idx + 1] === "string") ph[i] = "m";
      });
    });
  }

  function weigh(ph) {
    const w = ph.map(() => 0), vs = [];
    ph.forEach((p, i) => RAW_VOWELS.has(p) && vs.push(i));
    vs.forEach((i, n) => {
      const between = ph.slice(i + 1, n + 1 < vs.length ? vs[n + 1] : ph.length);
      w[i] = LONG.has(ph[i]) || between.length >= 2 || between.includes("M") || between.includes("H") ? 2 : 1;
    });
    return w;
  }

  function tokenize(pieces) {
    pieces = pieces.map(p => (typeof p === "string" ? p : [...p]));
    pronounce(pieces);
    const symbols = [BOS], weight = [0];
    let start = 0;
    while (start < pieces.length) {
      if (typeof pieces[start] === "string") {
        if (symbols[symbols.length - 1] !== pieces[start]) { symbols.push(pieces[start]); weight.push(0); }
        start++; continue;
      }
      let end = start;
      while (end < pieces.length && typeof pieces[end] !== "string") end++;
      const ws = weigh(pieces.slice(start, end).flat()); let k = 0;
      for (const word of pieces.slice(start, end)) {
        const last = symbols[symbols.length - 1];
        if (PHONE_SET.has(last) || last === UNK) { symbols.push(SP); weight.push(0); }
        for (const p of word) {
          const level = ws[k++];
          for (const item of WRITTEN_AS[p] || [p]) { symbols.push(item); weight.push(VOWEL_SET.has(item) ? level : 0); }
        }
      }
      start = end;
    }
    symbols.push(EOS); weight.push(0);
    if (!symbols.some(s => PHONE_SET.has(s) || s === UNK)) throw new Error("the text has nothing to pronounce");
    return { symbols, weight };
  }

  function phonemize(text) {
    if (typeof text !== "string" || !text.trim()) throw new Error("text must not be empty");
    const pieces = [];
    for (const piece of normalize(text).split(PIECE)) {
      if (!piece) continue;
      if (MARKS[piece]) { pieces.push(MARKS[piece]); continue; }
      const ph = wordPhones(piece);
      if (ph.length) pieces.push(ph);
    }
    const { symbols, weight } = tokenize(pieces);
    return { symbols, ids: symbols.map(s => ID[s]), weight };
  }
  const isPhone = s => PHONE_SET.has(s) || s === UNK;

  // ---- the model ----
  // Pinned to one revision of Alpa on Hugging Face, so a later model can't change the voice unannounced.
  const REV = "10f84e71ab6bf40f00859e1fa763156a44541763";
  const MODEL = `https://huggingface.co/77ethers/alpa/resolve/${REV}/onnx/alpa-v0.2.onnx`;
  const ORT = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.20.1/dist/";
  const SR = 24000, HOP = 256, VOICES = ["female", "male"], MODEL_MB = 23;
  let ready = null, session = null, busy = Promise.resolve(), O = null;   // O: the ONNX Runtime this voice runs on

  function script(src) {
    return new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => no(new Error("could not load " + src)); document.head.appendChild(s); });
  }
  // The model file, kept in the browser's Cache Storage after the first download.
  async function modelBytes(progress) {
    let cache = null;
    try { cache = await caches.open("alpa-" + REV.slice(0, 8)); const hit = await cache.match(MODEL); if (hit) return new Uint8Array(await hit.arrayBuffer()); } catch (e) { cache = null; }
    const r = await fetch(MODEL); if (!r.ok) throw new Error("could not download the voice");
    const total = +r.headers.get("content-length") || MODEL_MB * 1048576, reader = r.body.getReader(), parts = []; let got = 0;
    for (;;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); got += value.length; progress && progress(got, total); }
    const bytes = new Uint8Array(got); let at = 0; parts.forEach(p => { bytes.set(p, at); at += p.length; });
    try { cache && await cache.put(MODEL, new Response(bytes, { headers: { "Content-Type": "application/octet-stream" } })); } catch (e) {}
    return bytes;
  }
  // Whether the model is already on this device (so Listen can start without the download note).
  async function isCached() { try { return !!(await (await caches.open("alpa-" + REV.slice(0, 8))).match(MODEL)); } catch (e) { return false; } }
  function load(progress) {
    return ready || (ready = (async () => {
      // Use a runtime already on the page (Chant loads ONNX Runtime 1.23 with WebGPU), else load our own;
      // the one used is kept, so a runtime loaded later for Chant can't pull the session out from under us.
      if (!root.ort) { await script(ORT + "ort.wasm.min.js"); root.ort.env.wasm.wasmPaths = ORT; }
      O = root.ort;
      O.env.wasm.numThreads = 1;
      session = await O.InferenceSession.create(await modelBytes(progress), { executionProviders: ["wasm"] });
    })().catch(e => { ready = null; throw e; }));
  }

  // words: [[text, mark after it ("", ",", "।", "॥")], ...]. Returns the audio at 24 kHz and,
  // for each word the reader speaks, [index in words, start, end] in seconds.
  function speak(words, voice) {
    const job = busy.then(async () => {
      await load();
      const p = phonemize(words.map(([w, e]) => w + e).join(" "));
      const spoken = []; words.forEach(([w], i) => { try { if (phonemize(w).symbols.some(isPhone)) spoken.push(i); } catch (e) {} });
      const ort = O, i64 = a => new ort.Tensor("int64", BigInt64Array.from(a.map(BigInt)), [1, a.length]), one = x => new ort.Tensor("float32", Float32Array.from([x]), [1]);
      const out = await session.run({ tokens: i64(p.ids), weight: i64(p.weight), voice: new ort.Tensor("int64", BigInt64Array.from([BigInt(Math.max(0, VOICES.indexOf(voice)))]), [1]),
        speed: one(1), pitch_shift: one(0), pitch_range: one(1) });
      const audio = out.audio.data, dur = out.durations.data, sec = HOP / SR, spans = [];
      let at = 0, prev = false;
      p.symbols.forEach((s, i) => { const n = Number(dur[i]) * sec, ph = isPhone(s); if (ph) { if (!prev) spans.push([at, at]); spans[spans.length - 1][1] = at + n; } at += n; prev = ph; });
      const times = spans.length === spoken.length ? spoken.map((j, i) => [j, spans[i][0], spans[i][1]]) : [];
      return { audio, times, len: audio.length / SR };
    });
    busy = job.catch(() => {});
    return job;
  }
  // Up to 512 symbols go to the model at once; a longer text is spoken in parts at its daṇḍas.
  async function speakLong(words, voice) {
    const parts = [[]]; let n = 2;
    words.forEach(w => { const k = phonemize(w[0] + w[1]).symbols.length - 1; if (n + k > 500 && parts[parts.length - 1].length) { parts.push([]); n = 2; } parts[parts.length - 1].push(w); n += k; });
    if (parts.length === 1) return speak(words, voice);
    const outs = []; let base = 0, off = 0;
    for (const part of parts) { const r = await speak(part, voice); outs.push({ r, base, off }); base += part.length; off += r.len; }
    const audio = new Float32Array(outs.reduce((s, o) => s + o.r.audio.length, 0)); let k = 0;
    outs.forEach(o => { audio.set(o.r.audio, k); k += o.r.audio.length; });
    return { audio, len: off, times: outs.flatMap(o => o.r.times.map(([j, s, e]) => [j + o.base, s + o.off, e + o.off])) };
  }

  const api = { phonemize, normalize, load, isCached, speak: speakLong, SR, MODEL_MB, VOICES };
  root.Alpa = api;
  if (typeof module !== "undefined") module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
