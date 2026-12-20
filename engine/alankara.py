"""Alaṅkāras of meaning in a verse, by Daṇḍin's list (Kāvyādarśa, chapter 2).

A language model names each figure from the fixed list and quotes the words that
carry it; for comparisons it also names the four parts of the figure: what is
compared (upameya), what it is compared to (upamāna), the shared quality
(sādhāraṇa dharma) and the word of comparison (vācaka, such as iva, yathā, -vat).

As in engine/rasa.py, nothing here decides the figure by rule. The code checks that
every name is on the list and every quoted word is in the verse, and drops anything
else. Figures of sound (anuprāsa, yamaka) are counted from the text itself elsewhere.

    result = alankara.analyse(text, ask_model)   # ask_model(prompt) -> str
"""
from __future__ import annotations

from .rasa import _lookup, locate, tokens, verse_id
from .reader import ReaderError, clean_input, parse_model_json

# Daṇḍin's thirty-five figures of meaning (Kāvyādarśa 2.4–7), in his order.
DANDIN = [
    ("svabhāvokti", "natural description"), ("upamā", "simile"), ("rūpaka", "metaphor"),
    ("dīpaka", "illuminator: one word serving several clauses"), ("āvṛtti", "repetition"),
    ("ākṣepa", "denial or objection"), ("arthāntaranyāsa", "corroboration by a general truth"),
    ("vyatireka", "contrast: the compared surpasses the standard"), ("vibhāvanā", "effect without its cause"),
    ("samāsokti", "speech by implication"), ("atiśayokti", "hyperbole"), ("utprekṣā", "poetic fancy"),
    ("hetu", "cause"), ("sūkṣma", "subtle hint"), ("leśa", "concealment of a feeling"),
    ("yathāsaṃkhya", "respective order"), ("preyas", "expression of affection"),
    ("rasavat", "with a rasa portrayed"), ("ūrjasvin", "pride or vigour"),
    ("paryāyokta", "periphrasis"), ("samāhita", "fortunate coincidence"), ("udātta", "the exalted"),
    ("apahnuti", "denial to assert"), ("śleṣa", "double meaning"), ("viśeṣokti", "cause without its effect"),
    ("tulyayogitā", "equal pairing"), ("virodha", "apparent contradiction"),
    ("aprastutapraśaṃsā", "praise of the irrelevant"), ("vyājastuti", "praise in the guise of blame"),
    ("nidarśana", "illustration"), ("sahokti", "joint mention"), ("parivṛtti", "exchange"),
    ("āśīḥ", "benediction"), ("saṃkīrṇa", "combination of figures"), ("bhāvika", "vivid presentation"),
]
ALIASES = {"utpreksha": "utprekṣā", "upama": "upamā", "rupaka": "rūpaka", "slesa": "śleṣa", "shlesha": "śleṣa",
           "śliṣṭa": "śleṣa", "slista": "śleṣa", "atisayokti": "atiśayokti", "nidarshana": "nidarśana",
           "nidarśanā": "nidarśana", "samkirna": "saṃkīrṇa", "saṃsṛṣṭi": "saṃkīrṇa", "saṅkara": "saṃkīrṇa",
           "krama": "yathāsaṃkhya", "āśis": "āśīḥ", "aprastutaprasamsa": "aprastutapraśaṃsā"}
# Where the standard of comparison (upamāna) is drawn from.
DOMAINS = ["sky and weather", "water and rivers", "mountains and earth", "plants and flowers",
           "animals and birds", "the human body and beauty", "love and lovers", "gods and myth",
           "kingship and court", "ritual and religion", "objects and crafts", "light and fire",
           "abstract or other"]

PROMPT = """You are a scholar of Sanskrit poetics (alaṃkāraśāstra) reading {where} by the
classification of Daṇḍin's Kāvyādarśa, chapter 2. Name every figure of meaning
(arthālaṅkāra) in this verse.

Verse:
{text}

Choose each figure from Daṇḍin's thirty-five only: {figures}.
- Name a figure only if the verse carries it; a verse may have none, one or several.
  Where two figures are intertwined, name each; use saṃkīrṇa only for the combination itself.
- For upamā give its sub-type in Daṇḍin's terms if you can (for example dharmopamā,
  vastūpamā, viparyāsopamā, mālopamā), else null.
- For upamā, rūpaka, utprekṣā, vyatireka and nidarśana, name the four parts as far as the
  verse states them: upameya (what is compared), upamāna (what it is compared to),
  dharma (the shared quality) and vācaka (the word of comparison, such as iva, yathā,
  -vat, or null where there is none), quoting the words of the verse.
- Give the domain the upamāna is drawn from, one of: {domains}.
- Quote the words that carry each figure exactly as they appear in the verse, with its
  sandhi. Do not invent words.

Answer with JSON only, in this shape:
{{"figures": [{{"name": "<one of Daṇḍin's thirty-five>",
   "subtype": "<or null>",
   "words": ["<quoted>"],
   "upameya": {{"text": "<English>", "words": ["<quoted>"]}} or null,
   "upamana": {{"text": "<English>", "words": ["<quoted>"]}} or null,
   "dharma": {{"text": "<English>", "words": ["<quoted>"]}} or null,
   "vacaka": "<the word, or null>",
   "domain": "<one of the domains, or null>",
   "why": "<one English sentence>"}}],
 "summary": "<one short English line on how the verse is built>"}}"""


def _part(x, toks):
    if not isinstance(x, dict) or not x.get("text"):
        return None
    return {"text": str(x["text"])[:160], "at": locate(x.get("words") if isinstance(x.get("words"), list) else [], toks)}


def analyse(raw: str, ask_model, where: str = "a Sanskrit verse") -> dict:
    lines = clean_input(raw)
    prompt = PROMPT.format(where=where, text="\n".join(lines), figures=", ".join(f[0] for f in DANDIN),
                           domains="; ".join(DOMAINS))
    data = parse_model_json(ask_model(prompt))
    if not isinstance(data.get("figures"), list):
        raise ReaderError("The model's answer was not in the expected format. Try again.")
    toks = tokens(lines)
    figures = []
    for f in data["figures"][:8]:
        if not isinstance(f, dict):
            continue
        row = _lookup(ALIASES.get(str(f.get("name") or "").strip().lower(), f.get("name")), DANDIN)
        if not row:
            continue
        dom = str(f.get("domain") or "").strip().lower()
        figures.append({
            "name": row[0], "gloss": row[1],
            "subtype": str(f.get("subtype") or "")[:60] or None,
            "at": locate(f.get("words") if isinstance(f.get("words"), list) else [], toks),
            "upameya": _part(f.get("upameya"), toks), "upamana": _part(f.get("upamana"), toks),
            "dharma": _part(f.get("dharma"), toks),
            "vacaka": str(f.get("vacaka") or "")[:20] or None,
            "domain": next((d for d in DOMAINS if d == dom), None),
            "why": str(f.get("why") or "")[:300]})
    return {"figures": figures, "summary": str(data.get("summary") or "")[:200],
            "toks": toks, "iast": lines, "vid": verse_id(lines)}


LISTS = {"dandin": [list(f) for f in DANDIN], "domains": DOMAINS}
