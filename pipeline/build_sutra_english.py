"""English for each sūtra, from Śrīśa Chandra Vasu's translation of the Aṣṭādhyāyī
(1891–1898, public domain), as digitized and proofread for ashtadhyayi.com and published
in github.com/sanskrit/ashtadhyayi (vAsu-summary, the vRtti_eng field).

    python pipeline/build_sutra_english.py            # clones the repo into data/ashtadhyayi-repo

Writes web/data/sutras-en.json: sūtra number -> English. Vasu marks italics with _x_.
"""
import glob
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(ROOT, "data/ashtadhyayi-repo")
URL = "https://github.com/sanskrit/ashtadhyayi.git"
COMMIT = "5c9491ee"  # vAsu-summary as of 2026-10-22


def main():
    if not os.path.isdir(REPO):
        subprocess.run(["git", "clone", "-q", URL, REPO], check=True)
    subprocess.run(["git", "-C", REPO, "checkout", "-q", COMMIT], check=True)
    known = json.load(open(os.path.join(ROOT, "web/data/sutras.json"), encoding="utf-8"))
    out = {}
    for f in glob.glob(os.path.join(REPO, "vAsu-summary", "pada-*", "*.md")):
        code = os.path.basename(f)[:-3]
        m = re.search(r"^vRtti_eng:\s*(.+)$", open(f, encoding="utf-8").read(), re.M)
        if code in known and m and m.group(1).strip():
            out[code] = re.sub(r"[\s:\-—॥।]+$", "", re.sub(r"\s+", " ", m.group(1))).strip()
    out = dict(sorted(out.items(), key=lambda kv: [int(x) for x in kv[0].split(".")]))
    json.dump(out, open(os.path.join(ROOT, "web/data/sutras-en.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    print(f"{len(out)} of {len(known)} sūtras have English")


if __name__ == "__main__":
    main()
