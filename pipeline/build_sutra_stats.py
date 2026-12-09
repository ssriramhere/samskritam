"""How often each Aṣṭādhyāyī sūtra is at work in the Library, for the /sutras page.

    python pipeline/build_sutra_stats.py

Reads only what the site already publishes under web/data, so it counts exactly what
readers see:
  - each word's derivation (Vidyut prakriyā steps), linked from the verse files by w.x
  - each sandhi join's type, looked up in sandhi-rules.json (the AI citations)
A sūtra counts once per verse it works in, however many times it fires there.

Writes
  web/data/sutra-stats.json         texts, and per text {sūtra: verses using it}
  web/data/sutra-verses/<s>.json    up to 40 verse ids per text for each sūtra
"""
import glob
import json
import os
import re
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "web/data")
PER_TEXT = 40  # verse ids kept per text for each sūtra


def chapter_files(slug):
    files = [f for f in glob.glob(os.path.join(DATA, slug, "*.json"))
             if re.fullmatch(r"[\d.]+\.json", os.path.basename(f))]
    return sorted(files, key=lambda f: [int(x) for x in os.path.basename(f)[:-5].split(".")])


def derivations(slug):
    d = {}
    for f in glob.glob(os.path.join(DATA, slug, "d", "*.json")) + glob.glob(os.path.join(DATA, slug, "*-derivations.json")):
        d.update(json.load(open(f, encoding="utf-8")))
    return d


def main():
    known = json.load(open(os.path.join(DATA, "sutras.json"), encoding="utf-8"))
    rules = json.load(open(os.path.join(DATA, "sandhi-rules.json"), encoding="utf-8"))["r"]
    texts = json.load(open(os.path.join(DATA, "texts.json"), encoding="utf-8"))
    out, sandhi = {"texts": [], "counts": {}}, set()
    verses = defaultdict(lambda: defaultdict(list))
    for t in texts:
        slug, deriv, counts, n = t["slug"], derivations(t["slug"]), Counter(), 0
        for f in chapter_files(slug):
            sf = f[:-5] + "-sandhi.json"
            joins = json.load(open(sf, encoding="utf-8")) if os.path.exists(sf) else {}
            for v in json.load(open(f, encoding="utf-8"))["verses"]:
                n += 1
                used = set()
                for w in v.get("w", []):
                    for step in deriv.get(w.get("x"), {}).get("s", []):
                        used.add(step[0])
                for c in (joins.get(v["id"]) or {}).get("c", []):
                    for j in c["j"]:
                        for step in rules.get(j["k"], {}).get("s", []):
                            used.add(step[0])
                            sandhi.add(step[0])
                for s in used & known.keys():
                    counts[s] += 1
                    if len(verses[s][slug]) < PER_TEXT:
                        verses[s][slug].append(v["id"])
        out["texts"].append({"slug": slug, "title": t["title"], "n": n})
        out["counts"][slug] = dict(counts.most_common())
        print(f"{slug}: {n} verses, {len(counts)} sūtras")
    out["sandhi"] = sorted(sandhi & known.keys(), key=lambda s: [int(x) for x in s.split(".")])
    json.dump(out, open(os.path.join(DATA, "sutra-stats.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    vdir = os.path.join(DATA, "sutra-verses")
    os.makedirs(vdir, exist_ok=True)
    for f in os.listdir(vdir):
        os.remove(os.path.join(vdir, f))
    for s, by in verses.items():
        json.dump(by, open(os.path.join(vdir, f"{s}.json"), "w", encoding="utf-8"), separators=(",", ":"))
    print(f"{len(verses)} sūtras in use of {len(known)}")


if __name__ == "__main__":
    main()
