"""Rasa and alaṅkāra for every verse of a text, by one or more models, for the
kāvya study of the Meghadūta (and later other texts). Standard library plus the engine.

    export OPENROUTER_API_KEY=...
    python pipeline/kavya.py meghaduta                                   # both models, both tasks
    python pipeline/kavya.py meghaduta --models google/gemini-4-argon --tasks rasa --limit 3

Each verse goes to each model separately, with the same prompts the Verse Reader uses
(engine/rasa.py, engine/alankara.py), so the models can be compared. Writes
data/kavya/<slug>/<task>-<model>.json: {"model", "prompt_sha", "verses": {id: result}}.
Re-running resumes: verses already done by that model are skipped. Failed verses are
listed at the end and retried on the next run.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import llm  # noqa: E402
from engine import alankara, rasa  # noqa: E402

TITLES = {"meghaduta": "Kālidāsa's Meghadūta", "kumarasambhava": "Kālidāsa's Kumārasaṃbhava",
          "rtusamhara": "the Ṛtusaṃhāra", "gita": "the Bhagavad Gītā"}
MODELS = ["google/gemini-4-argon", "anthropic/claude-opus-5.5"]
TASKS = {"rasa": (rasa.analyse, rasa.PROMPT), "alankara": (alankara.analyse, alankara.PROMPT)}


def verses(slug):
    out = []
    files = [f for f in glob.glob(os.path.join(ROOT, "web/data", slug, "*.json")) if re.fullmatch(r"\d+\.json", os.path.basename(f))]
    for f in sorted(files, key=lambda f: int(os.path.basename(f)[:-5])):
        for v in json.load(open(f, encoding="utf-8"))["verses"]:
            lines = v["iast"] if isinstance(v["iast"], list) else [v["iast"]]
            out.append((v["id"], "\n".join(l for l in lines if l)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--models", default=",".join(MODELS))
    ap.add_argument("--tasks", default="rasa,alankara")
    ap.add_argument("--provider", default="openrouter")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    vs = verses(a.slug)[: a.limit or None]
    where = f"a verse of {TITLES.get(a.slug, a.slug)}"
    outdir = os.path.join(ROOT, "data/kavya", a.slug)
    os.makedirs(outdir, exist_ok=True)
    failed = []
    for model in a.models.split(","):
        llm.check(a.provider, model)
        for task in a.tasks.split(","):
            fn, prompt = TASKS[task]
            path = os.path.join(outdir, f"{task}-{model.replace('/', '_')}.json")
            store = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"verses": {}}
            store.update({"model": model, "task": task, "prompt_sha": hashlib.sha1(prompt.encode()).hexdigest()[:12]})
            todo = [(i, t) for i, t in vs if i not in store["verses"]]
            print(f"{task} · {model}: {len(todo)} of {len(vs)} verses to do")

            def ask(p):
                for attempt in range(3):
                    try:
                        return llm.chat(a.provider, model, p, max_tokens=4000)[0]
                    except Exception:
                        if attempt == 2:
                            raise
                        time.sleep(5 * (attempt + 1))

            def one(item):
                vid, text = item
                try:
                    r = fn(text, ask, where) if task == "alankara" else fn(text, ask)
                    r.pop("toks", None)
                    return vid, r
                except Exception as e:  # noqa: BLE001
                    return vid, e

            with ThreadPoolExecutor(a.workers) as ex:
                for n, (vid, r) in enumerate(ex.map(one, todo), 1):
                    if isinstance(r, Exception):
                        failed.append(f"{task} {model} {vid}: {r}")
                    else:
                        store["verses"][vid] = r
                    if n % 10 == 0 or n == len(todo):
                        json.dump(store, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                        print(f"  {n}/{len(todo)}")
            json.dump(store, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if failed:
        print(f"{len(failed)} failed (rerun to retry):", *failed[:20], sep="\n  ")


if __name__ == "__main__":
    main()
