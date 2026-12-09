"""How often each verbal root of the Dhātupāṭha is used in the Library, for the /roots page.

    python pipeline/build_root_stats.py

Reads what the site publishes under web/data, so it counts the Library as readers see it:
every word whose grammar label is verbal (finite verbs, participles, absolutives,
infinitives, gerundives), with its Digital Corpus of Sanskrit (DCS) dictionary form.

Each dictionary form is traced to a root of Vidyut's Dhātupāṭha:
  1. Prefixes go, using the DCS dictionary's own list of each verb's prefixes. A prefix
     and root are accepted only if Vidyut's sandhi table joins them into the listed form
     (sam + ava + i -> samave; prati + sthā -> pratiṣṭhā).
  2. Causatives in -ay count for their root (sthāpay -> sthā, gamay -> gam); class-10
     stems match their own entries (cintay -> cint).
  3. Where one spelling has several Dhātupāṭha entries, the one Vidyut's own derivations
     of these texts use wins, then the class the DCS gives.
Two Pāṇinian substitutes are counted with the root they replace: paś (for dṛś) and
vadh (for han). Desiderative and denominative stems (cikīrṣ, mantray) have no entry
and are counted apart.

Needs data/dcs-repo with dcs/data/conllu/lookup (fetched here if missing) and vidyut-data.

Writes
  web/data/root-stats.json          the Dhātupāṭha, and per root: uses in each text,
                                    English (DCS), commonest forms, kinds of form
  web/data/root/<code>.json         per root, by text: verses (up to 40), finite forms by
                                    lakāra, the attested paradigm, and prefixes
"""
import csv
import glob
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import vidyut.prakriya as VP  # noqa: E402
from vidyut.lipi import Scheme, transliterate  # noqa: E402

from engine.verify import to_slp1  # noqa: E402

DATA = os.path.join(ROOT, "web/data")
DCS = os.path.join(ROOT, "data/dcs-repo")
DICT = os.path.join(DCS, "dcs/data/conllu/lookup/dictionary.csv")
PER_TEXT = 40
FINITE = {"present", "imperative", "optative", "imperfect", "past", "perfect", "aorist", "future",
          "conditional", "injunctive", "benedictive", "verb", "1st person", "2nd person", "3rd person"}
KIND = {"participle": "Part", "absolutive": "Conv", "infinitive": "Inf", "gerundive": "Gdv"}
SUBSTITUTE = {"paś": "dṛś", "vadh": "han", "ghātay": "han"}
SPELLING = {"dham": "dhmā", "ṛch": "ṛcch", "svaj": "svañj", "dīv": "div", "vip": "vep",
            "spṛdh": "spardh", "kṣan": "kṣaṇ"}  # DCS spelling -> Dhātupāṭha spelling
GANA = {1: "bhvādi", 2: "adādi", 3: "juhotyādi", 4: "divādi", 5: "svādi", 6: "tudādi",
        7: "rudhādi", 8: "tanādi", 9: "kryādi", 10: "curādi"}


def iast(s):
    return transliterate(s, Scheme.Slp1, Scheme.Iast)


def norm(u):  # aupadeśika spelling without accents, for matching Vidyut's step text
    return re.sub("[॒̭̱॑]", "", u).replace("m̐", "̐")


LAKARA = {"present": "present", "past": "past", "perfect": "past", "aorist": "past", "imperfect": "imperfect",
          "imperative": "imperative", "optative": "optative", "future": "future"}


def lakara(en):  # the corpus labels the perfect and the aorist alike as "past"
    return LAKARA.get(en.split(",")[0].strip(), "other")


def slot(en):  # "3|singular" for a finite verb's person and number
    m = re.search(r"(\d)\w\w person, (singular|dual|plural)", en)
    return f"{m.group(1)}|{m.group(2)}" if m else None


def kind(en):
    head = en.split(",")[0].strip()
    if head in KIND:
        return KIND[head]
    return "Fin" if head in FINITE else None


def dictionary():
    if not os.path.exists(DICT):
        subprocess.run(["git", "-C", DCS, "sparse-checkout", "add", "dcs/data/conllu/lookup"], check=True)
    csv.field_size_limit(10 ** 9)
    rows = list(csv.reader(open(DICT, encoding="utf-8"), delimiter="\t"))[1:]
    is_verb = lambda g: bool(re.search(r"\d+\.\s*[PĀ]", g))
    roots, prefixed, meaning, classes = {}, {}, {}, defaultdict(str)
    for r in rows:
        if len(r) < 5 or not is_verb(r[2]):
            continue
        if r[3]:
            prefixed[r[1]] = r[3]
        else:
            roots.setdefault(r[1], r[2])
            if len(r[4]) > len(meaning.get(r[1], "")):
                meaning[r[1]] = r[4]
            classes[r[1]] += r[2] + ","
    return roots, prefixed, meaning, classes


def main():
    roots, prefixed, meaning, classes = dictionary()
    rules = defaultdict(list)
    with open(os.path.join(ROOT, "vidyut-data/sandhi/rules.csv"), encoding="utf-8") as f:
        for first, second, result in list(csv.reader(f))[1:]:
            rules[first].append((second, result))
    slp_roots = {to_slp1(r): r for r in roots}

    def joins(p, r):
        if p.endswith("H"):
            return set().union(*(joins(p[:-1] + e, r) for e in ("r", "z", "S", "s", "_")))
        p = p.rstrip("_")
        out = {p + r}
        if r.startswith("C") and p[-1:] in "aAiIuUeo":
            out.add(p + "c" + r)
        for k in range(1, min(3, len(p)) + 1):
            for second, result in rules.get(p[-k:], []):
                if r.startswith(second):
                    out.add((p[:-k] + result + r[len(second):]).replace(" ", ""))
        more = set()
        for x in out:
            x = x.replace("tsT", "tT").replace("dsT", "tT")  # ud + sthā -> utthā
            y = re.sub(r"([iIuUfr])s", r"\1z", x).replace("zT", "zW").replace("zt", "zw")
            more |= {y, re.sub(r"r([aAiIuU]*)n", r"r\1R", x), re.sub(r"r([aAiIuU]*)n", r"r\1R", y)}
        return out | more

    cache = {}

    def root_of(lemma):
        if lemma not in cache:
            r = lemma if lemma in roots else None
            if r is None and lemma in prefixed:
                p, target = to_slp1(prefixed[lemma]), to_slp1(lemma)
                hits = [s for s in slp_roots if target in joins(p, s)]
                r = slp_roots[max(hits, key=len)] if hits else None
            cache[lemma] = SUBSTITUTE.get(r, r)
        return cache[lemma]

    # the Dhātupāṭha, with each entry's root as it appears after its markers go
    vy = VP.Vyakarana()
    dp = []
    for e in VP.Data(os.path.join(ROOT, "vidyut-data/prakriya")).load_dhatu_entries():
        p = vy.derive(e.dhatu)
        dp.append({"code": e.code, "f": iast(p[0].text) if p else None, "g": int(e.code[:2]),
                   "u": norm(iast(e.dhatu.aupadeshika)),
                   "up": transliterate(e.dhatu.aupadeshika, Scheme.Slp1, Scheme.Devanagari),
                   "artha": transliterate(e.artha, Scheme.Slp1, Scheme.Devanagari)})
    by_form, by_u = defaultdict(list), defaultdict(list)
    for i, x in enumerate(dp):
        if x["f"]:
            by_form[x["f"]].append(i)
        by_u[x["u"]].append(i)
    gana_of = lambda f: [int(x) for x in re.findall(r"(\d+)\.\s*[PĀ]", classes.get(f, ""))]
    used_by_vidyut = Counter()
    for f in glob.glob(os.path.join(DATA, "*/d/*.json")) + glob.glob(os.path.join(DATA, "*/*-derivations.json")):
        for d in json.load(open(f, encoding="utf-8")).values():
            for step in d["s"]:
                if step[0] == "1.3.1":
                    used_by_vidyut[norm(step[2])] += 1
                    break
    preferred = {}
    for u, _ in used_by_vidyut.most_common():
        cands = by_u.get(u, [])
        if cands and dp[cands[0]]["f"] and dp[cands[0]]["f"] not in preferred:
            gs = gana_of(dp[cands[0]]["f"])
            preferred[dp[cands[0]]["f"]] = next((i for i in cands if dp[i]["g"] in gs), cands[0])

    def variants(r):
        out = [SPELLING.get(r, r)]
        if r.endswith("ā"):
            out += [r[:-1] + x for x in ("e", "ai", "o")]
        if r.endswith("ṛ"):
            out.append(r[:-1] + "ṝ")
        if r.endswith("ay") and len(r) > 3:  # causative or class-10 stem
            stems = {r[:-2]}
            if r[:-2].endswith("p"):
                stems.add(r[:-3])
            for b in sorted(stems):
                for a, z in (("ā", "a"), ("e", "i"), ("o", "u"), ("ār", "ṛ"), ("ar", "ṛ"), ("ī", "i"), ("ū", "u"),
                             ("āv", "u"), ("āv", "ū"), ("āy", "ai")):
                    if a in b:
                        stems.add(b[::-1].replace(a[::-1], z[::-1], 1)[::-1])
            for b in sorted(stems, key=lambda x: (-len(x), x)):
                out += [b + "i", b] + ([b[:-1] + "ṝ"] if b.endswith("ṛ") else [])
        return out

    def entry(r):
        for x in variants(r):
            if x in preferred:
                return preferred[x]
        for x in variants(r):
            if by_form.get(x):
                gs = gana_of(x) or gana_of(r)
                return next((i for i in by_form[x] if dp[i]["g"] in gs), by_form[x][0])
        return None

    texts = json.load(open(os.path.join(DATA, "texts.json"), encoding="utf-8"))
    per, forms, kinds, lemmas = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    verses = defaultdict(lambda: defaultdict(list))
    nforms, apart, unmatched = {}, Counter(), Counter()
    text_lak, text_slot = defaultdict(Counter), defaultdict(Counter)
    lak = defaultdict(lambda: defaultdict(Counter))
    lak_forms = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    para = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    pref = defaultdict(Counter)
    for t in texts:
        slug, n = t["slug"], 0
        idx = os.path.join(DATA, slug, "index.json")
        labels = json.load(open(idx, encoding="utf-8")).get("labels") if os.path.exists(idx) else None
        files = [f for f in glob.glob(os.path.join(DATA, slug, "*.json")) if re.fullmatch(r"[\d.]+\.json", os.path.basename(f))]
        for f in sorted(files, key=lambda f: [int(x) for x in os.path.basename(f)[:-5].split(".")]):
            for v in json.load(open(f, encoding="utf-8"))["verses"]:
                seen = set()
                for w in v.get("w", []):
                    en = w.get("en") if "en" in w else (labels[w["lb"]][1] if labels and "lb" in w else "")
                    k = kind(en or "")
                    if not k or not w.get("l"):
                        continue
                    n += 1
                    if k == "Fin":
                        text_lak[slug][lakara(en)] += 1
                        if slot(en):
                            text_slot[slug][slot(en)] += 1
                    r = root_of(w["l"])
                    i = entry(r) if r else None
                    if i is None:
                        (unmatched if r else apart)[w["l"]] += 1
                        continue
                    per[i][slug] += 1
                    forms[i][w["f"]] += 1
                    kinds[i][k] += 1
                    lemmas[i][r] += 1
                    pref[i][prefixed.get(w["l"], "")] += 1
                    if k == "Fin":
                        lk = lakara(en)
                        lak[i][slug][lk] += 1
                        lak_forms[i][slug][lk][w["f"]] += 1
                        if slot(en) and lk != "other":
                            para[i][slug][f"{lk}|{slot(en)}"][w["f"]] += 1
                    if i not in seen and len(verses[i][slug]) < PER_TEXT:
                        verses[i][slug].append(v["id"])
                    seen.add(i)
        nforms[slug] = n
        print(f"{slug}: {n} verbal forms")

    def english(i):
        own = dp[i]["f"]
        best = max(lemmas[i], key=lambda r: (r == own or SPELLING.get(r) == own, lemmas[i][r]))
        senses = [s.strip() for s in meaning.get(best, "").split(";")]
        senses = [s for s in senses if s and not s.startswith("[") and s[0].islower()]
        senses = [s for s in senses if s.startswith("to ")]  # English verb senses only (drops German/Hindi notes)
        return "; ".join(dict.fromkeys(senses))[:400]

    def shown(x):  # Vidyut's form for a class-10 root keeps the -i of ṇic (pūji); show the root (pūj)
        f = x["f"] or ""
        return f[:-1] if x["g"] == 10 and f.endswith("i") and len(f) > 2 else f

    out = {"texts": [{"slug": t["slug"], "title": t["title"], "n": nforms[t["slug"]]} for t in texts],
           "gana": GANA,
           "dp": [[x["code"], shown(x), x["up"], x["artha"]] for x in dp],
           "roots": {}, "apart": sum(apart.values()), "unmatched": sum(unmatched.values()),
           "lakara": {s: dict(c) for s, c in text_lak.items()}, "slots": {s: dict(c) for s, c in text_slot.items()}}
    for i in sorted(per, key=lambda i: -sum(per[i].values())):
        out["roots"][dp[i]["code"]] = {"t": dict(per[i]), "en": english(i), "forms": forms[i].most_common(8),
                                      "k": dict(kinds[i]), "via": [r for r, _ in lemmas[i].most_common(4)]}
    json.dump(out, open(os.path.join(DATA, "root-stats.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    vdir = os.path.join(DATA, "root")
    os.makedirs(vdir, exist_ok=True)
    for f in os.listdir(vdir):
        os.remove(os.path.join(vdir, f))
    for i in per:
        detail = {"v": verses[i],
                  "lak": {s: dict(c) for s, c in lak[i].items()},
                  "lf": {s: {l: c.most_common(3) for l, c in by.items()} for s, by in lak_forms[i].items()},
                  "para": {s: {cell: [sum(c.values()), c.most_common(3)] for cell, c in by.items()} for s, by in para[i].items()},
                  "pref": pref[i].most_common(12)}
        json.dump(detail, open(os.path.join(vdir, f"{dp[i]['code']}.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, separators=(",", ":"))
    total = sum(sum(c.values()) for c in per.values())
    print(f"{len(per)} roots of {len(dp)}; {total} forms traced, {out['apart']} desiderative/denominative apart, "
          f"{out['unmatched']} without a Dhātupāṭha entry")
    print("apart:", apart.most_common(8), "unmatched:", unmatched.most_common(8))


if __name__ == "__main__":
    main()
