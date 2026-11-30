"""Blind comparison of translation models on verses already translated for the site.

    python pipeline/compare_translations.py mahabharata
    python pipeline/compare_translations.py mahabharata --n 50 --models google/gemini-3.8-flash google/gemini-4-argon

Picks --n verses at random (the same ones every run) from the published parts of a
text, translates them again with each model in --models using exactly the prompt
the site's translations used, and writes data/compare/<slug>.html: the Sanskrit and
each translation under a letter, shuffled per verse, with the model names hidden
until you reveal them. Nothing on the site changes. Each model's token use and cost
(as OpenRouter reports it) is printed, with what the whole remaining text would cost.
"""
import argparse
import html
import json
import os
import random
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from translate import ROOT, prompt_for  # noqa: E402


def ask(model, prompt):
    body = {"model": model, "max_tokens": 4000, "usage": {"include": True},
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                 "HTTP-Referer": "https://samskritam.ai", "X-Title": "Samskritam.ai translation comparison"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.loads(r.read())
            break
        except Exception:
            if attempt == 3:
                raise
    text = re.sub(r"```(?:json)?", "", d["choices"][0]["message"]["content"] or "")
    m = re.search(r"\{.*\}", text, re.S)
    out = (json.loads(m.group())["translation"] if m else "").strip()
    u = d.get("usage") or {}
    return out, u.get("prompt_tokens", 0), u.get("completion_tokens", 0), float(u.get("cost") or 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--models", nargs="+", default=["google/gemini-3.8-flash", "google/gemini-4-argon"])
    ap.add_argument("--remaining", type=int, default=51000, help="verses still to translate, for the cost estimate")
    a = ap.parse_args()
    if not os.environ.get("OPENROUTER_API_KEY"):
        sys.exit("Set OPENROUTER_API_KEY first.")

    tdir = os.path.join(ROOT, "web/data", a.slug)
    tindex = json.load(open(os.path.join(tdir, "index.json"), encoding="utf-8"))
    labels = {c["id"]: c["label"] for c in tindex["chapters"]}
    pool, current = [], {}
    for c in tindex["chapters"]:
        f = os.path.join(tdir, f"{c['id']}-translations.json")
        if not os.path.exists(f):
            continue
        tr = json.load(open(f, encoding="utf-8"))
        for v in json.load(open(os.path.join(tdir, f"{c['id']}.json"), encoding="utf-8"))["verses"]:
            if v.get("w") and v["id"] in tr["t"]:
                for w in v["w"]:
                    if "lb" in w:
                        w["sa"], w["en"] = tindex["labels"][w["lb"]]
                pool.append(v)
                current[v["id"]] = (tr.get("model", "current"), tr["t"][v["id"]])
    rnd = random.Random(108)
    sample = sorted(rnd.sample(pool, min(a.n, len(pool))),
                    key=lambda v: [int(x) for x in v["id"].split(".")])
    print(f"{a.slug}: {len(sample)} verses, comparing {current[sample[0]['id']][0]} with {', '.join(a.models)}")

    out_dir = os.path.join(ROOT, "data/compare")
    os.makedirs(out_dir, exist_ok=True)
    cache_f = os.path.join(out_dir, f"{a.slug}.json")
    cache = json.load(open(cache_f, encoding="utf-8")) if os.path.exists(cache_f) else {}

    def job(mv):
        m, v = mv
        key = f"{m}|{v['id']}"
        if key in cache:
            return key, cache[key]
        try:
            t, pi, po, cost = ask(m, prompt_for(a.slug, v, labels))
        except Exception as e:
            t, pi, po, cost = f"(failed: {e})", 0, 0, 0.0
        return key, {"t": t, "in": pi, "out": po, "cost": cost}

    with ThreadPoolExecutor(6) as ex:
        for key, r in ex.map(job, [(m, v) for m in a.models for v in sample]):
            cache[key] = r
    json.dump(cache, open(cache_f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"\n{'model':32} {'in tok/verse':>12} {'out tok/verse':>13} {'$/verse':>9} {'remaining ' + str(a.remaining):>16}")
    for m in a.models:
        rs = [cache[f"{m}|{v['id']}"] for v in sample]
        n = len(rs)
        per = sum(r["cost"] for r in rs) / n
        print(f"{m:32} {sum(r['in'] for r in rs) / n:12.0f} {sum(r['out'] for r in rs) / n:13.0f} "
              f"{per:9.5f} {'$%.0f' % (per * a.remaining):>16}")
    print("(cost as reported by OpenRouter; the same models through Google Cloud bill the same tokens to your credits)")

    # The page: each verse's translations under shuffled letters; names revealed on request.
    names = [current[sample[0]["id"]][0]] + a.models
    rows = []
    for i, v in enumerate(sample):
        opts = [(names[0], current[v["id"]][1])] + [(m, cache[f"{m}|{v['id']}"]["t"]) for m in a.models]
        rnd.shuffle(opts)
        cells = "".join(
            f'<div class="opt"><label><input type="radio" name="v{i}" value="{html.escape(m)}"> '
            f'<b>{chr(65 + j)}</b></label> {html.escape(t)} <span class="who">{html.escape(m)}</span></div>'
            for j, (m, t) in enumerate(opts))
        sa = "<br>".join(html.escape(x) for x in v["iast"])
        rows.append(f'<section><h2>{v["id"]}</h2><p class="sa">{sa}</p>{cells}</section>')
    page = f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Translation comparison · {a.slug}</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#171a2c;background:#fbfaf5}}
h1{{font-size:1.4rem}} h2{{font-size:1rem;margin:0 0 4px;color:#5a5f78}}
section{{border-top:1px solid #d9dbe5;padding:14px 0}} .sa{{font-style:italic;margin:0 0 8px}}
.opt{{margin:6px 0;padding:8px 10px;border:1px solid #d9dbe5;border-radius:8px;background:#fff}}
.who{{display:none;color:#b07800;font-size:.85rem;margin-left:6px}} body.reveal .who{{display:inline}}
button{{font:inherit;padding:8px 14px;border-radius:8px;border:1px solid #333f99;background:#333f99;color:#fff;cursor:pointer}}
#tally{{white-space:pre;font-family:ui-monospace,monospace;margin-top:10px}}
</style>
<h1>Which translation is best? ({len(sample)} verses, {a.slug})</h1>
<p>For each verse, pick the translation you would rather publish. The letters are shuffled per verse; the
models stay hidden until you press the button at the end.</p>
{''.join(rows)}
<p><button onclick="document.body.classList.add('reveal');tally()">Reveal models and count</button></p>
<div id="tally"></div>
<script>
function tally(){{const c={{}};let n=0;document.querySelectorAll('input:checked').forEach(r=>{{c[r.value]=(c[r.value]||0)+1;n++}});
document.getElementById('tally').textContent=n+' verses judged\\n'+Object.entries(c).sort((a,b)=>b[1]-a[1]).map(([m,k])=>m+': '+k).join('\\n')}}
</script>"""
    page_f = os.path.join(out_dir, f"{a.slug}.html")
    open(page_f, "w", encoding="utf-8").write(page)
    print(f"\nOpen {page_f}")


if __name__ == "__main__":
    main()
