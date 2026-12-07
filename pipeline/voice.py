"""Read the verses aloud with Alpa, and time every word, for the Listen player.

    python pipeline/voice.py                      # the short texts, both voices
    python pipeline/voice.py gita meghaduta       # only these texts
    python pipeline/voice.py --voices female gita

For each chapter and voice it writes one MP3 of all the chapter's verses, read
one after another, to data/voice/<slug>/<chapter>-<voice>-<hash>.mp3 (the hash
of the audio is in the name, so a changed file gets a new address and no cache
serves the old one), and web/data/<slug>/<chapter>-voice.json: for each voice
its file and, for each verse, where it starts and ends in that file and where
each word of the printed verse starts and ends. The audio is uploaded with
scripts/upload_voice.mjs, which also writes web/data/audio.json; the site shows
Listen only for verses whose chapter has a -voice.json and once audio.json is
there.

Alpa by Ekansh Srivastva (alpa.blog, huggingface.co/77ethers/alpa, Apache-2.0) is downloaded on the first run
to data/voice/alpa/: the ONNX model and its text reader (alpa/text.py), which
turns Devanagari into the model's phonemes. The model also returns how many
frames each phoneme lasts, and those give the word times: nothing is guessed.

    pip install onnxruntime soundfile numpy
"""
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web", "data")
OUT = os.path.join(ROOT, "data", "voice")
ALPA = os.path.join(OUT, "alpa")
HF = "https://huggingface.co/77ethers/alpa/resolve/10f84e71ab6bf40f00859e1fa763156a44541763/"  # pinned: the revision web/alpa.js uses
MODEL = "onnx/alpa-v0.2.onnx"
FILES = [MODEL, "onnx/alpa-v0.2.json", "alpa/__init__.py", "alpa/text.py", "THIRD_PARTY_NOTICES.md"]
SHORT = ["gita", "meghaduta", "kumarasambhava", "rtusamhara", "kathopanisad", "astavakragita"]
VOICES = ["female", "male"]
GAP = 0.6           # seconds of silence between verses in a chapter file
LEVEL = 0.85        # libsndfile MP3 compression level: 0.85 gives a constant 32 kbps at 24 kHz


def fetch_alpa():
    for f in FILES:
        dest = os.path.join(ALPA, f)
        if os.path.exists(dest):
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        print(f"downloading {f}")
        urllib.request.urlretrieve(HF + f, dest + ".part")
        os.replace(dest + ".part", dest)


def load():
    fetch_alpa()
    sys.path.insert(0, ALPA)
    import onnxruntime as ort
    from alpa import text as atext
    cfg = json.load(open(os.path.join(ALPA, "onnx/alpa-v0.2.json"), encoding="utf-8"))
    if cfg["frontend_fingerprint"] != atext.frontend_fingerprint():
        sys.exit("Alpa's text reader does not match its model: delete data/voice/alpa and run again")
    sess = ort.InferenceSession(os.path.join(ALPA, MODEL), providers=["CPUExecutionProvider"])
    return sess, cfg, atext


def verse_text(v):
    """The verse as printed, a word list per half with the keys the page gives
    its word spans ("half.word"), commas at the pāda breaks and a daṇḍa at the end
    of each half (॥ after the last)."""
    words = []
    for li, line in enumerate(v["dev"]):
        toks = v.get("lt") and v["lt"][li]
        ws = [(f"{li}.{j}", t[1]) for j, t in enumerate(toks)] if toks else [(None, w) for w in line.split()]
        pb = set((v.get("pb") or [[]] * len(v["dev"]))[li] or []) if toks else set()
        for j, (k, w) in enumerate(ws):
            end = "॥" if (li == len(v["dev"]) - 1 and j == len(ws) - 1) else "।" if j == len(ws) - 1 else "," if j in pb else ""
            words.append((k, w, end))
    return words


def speak(sess, cfg, atext, words, voice, speed=1.0):
    """Audio and [key, start, end] for each word that has a key, in seconds."""
    text = " ".join(w + e for _, w, e in words)
    p = atext.phonemize(text)
    if len(p.ids) > cfg["max_tokens"]:
        raise ValueError("too long")
    audio, frames = sess.run(None, {
        "tokens": np.array([p.ids], np.int64), "weight": np.array([p.weight], np.int64),
        "voice": np.array([cfg["voices"].index(voice)], np.int64), "speed": np.array([speed], np.float32),
        "pitch_shift": np.array([0.0], np.float32), "pitch_range": np.array([1.0], np.float32)})
    audio, frames = audio[0], frames[0]
    sec = cfg["hop"] / cfg["sample_rate"]
    phone = set(atext.PHONES) | {atext.UNK}
    spans, t, prev = [], 0.0, None       # one [start, end] per spoken word, in order
    for sym, n in zip(p.symbols, frames):
        if sym in phone:
            if prev not in phone:
                spans.append([t, t])
            spans[-1][1] = t + n * sec
        t += n * sec
        prev = sym
    # Words the reader says nothing for (none expected) would shift the rest: then give no word times.
    spoken = [k for k, w, _ in words if any(s in phone for s in atext.phonemize(w).symbols)]
    times = [[k, round(a, 3), round(b, 3)] for k, (a, b) in zip(spoken, spans) if k] if len(spoken) == len(spans) else []
    return audio, times


def mp3(samples, rate, path):
    import soundfile as sf
    tmp = path + ".part.mp3"
    sf.write(tmp, samples, rate, format="MP3", bitrate_mode="CONSTANT", compression_level=LEVEL)
    os.replace(tmp, path)


def chapters(slug):
    names = [f[:-5] for f in os.listdir(os.path.join(WEB, slug)) if re.fullmatch(r"[\d.]+\.json", f)]
    return sorted(names, key=lambda c: [int(x) for x in c.split(".")])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("texts", nargs="*", default=SHORT)
    ap.add_argument("--voices", nargs="+", default=VOICES, choices=VOICES)
    a = ap.parse_args()
    sess, cfg, atext = load()
    rate = cfg["sample_rate"]
    for slug in a.texts:
        os.makedirs(os.path.join(OUT, slug), exist_ok=True)
        for ch in chapters(slug):
            verses = json.load(open(os.path.join(WEB, slug, f"{ch}.json"), encoding="utf-8"))["verses"]
            dest = os.path.join(WEB, slug, f"{ch}-voice.json")
            out = json.load(open(dest, encoding="utf-8")) if os.path.exists(dest) else {"v": 1, "voices": {}}
            for voice in a.voices:
                parts, idx, t, untimed = [], {}, 0.0, 0
                for v in verses:
                    words = verse_text(v)
                    try:
                        audio, times = speak(sess, cfg, atext, words, voice)
                    except ValueError:      # longer than one utterance: read it half by half
                        audio, times, off = [], [], 0.0
                        for li in range(len(v["dev"])):
                            half = [w for w in words if (w[0] or "").split(".")[0] == str(li)] or words
                            au, tm = speak(sess, cfg, atext, half, voice)
                            audio.append(au)
                            times += [[k, round(s + off, 3), round(e + off, 3)] for k, s, e in tm]
                            off += len(au) / rate
                        audio = np.concatenate(audio)
                    if not times:
                        untimed += 1
                    dur = len(audio) / rate
                    idx[v["id"]] = {"s": round(t, 3), "e": round(t + dur, 3), "w": [[k, round(s + t, 3), round(e + t, 3)] for k, s, e in times]}
                    parts += [audio, np.zeros(int(GAP * rate), np.float32)]
                    t += dur + GAP
                samples = np.concatenate(parts).astype(np.float32)
                h = hashlib.sha256(samples.tobytes()).hexdigest()[:10]
                name = f"{ch}-{voice}-{h}.mp3"
                path = os.path.join(OUT, slug, name)
                for old in os.listdir(os.path.join(OUT, slug)):
                    if old.startswith(f"{ch}-{voice}-") and old != name:
                        os.remove(os.path.join(OUT, slug, old))
                if not os.path.exists(path):
                    mp3(samples, rate, path)
                out["voices"][voice] = {"file": f"{slug}/{name}", "verses": idx}
                print(f"{slug} {ch} {voice}: {len(verses)} verses, {t / 60:.1f} min" + (f", {untimed} without word times" if untimed else ""), flush=True)
            with open(dest + ".part", "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(dest + ".part", dest)


if __name__ == "__main__":
    main()
