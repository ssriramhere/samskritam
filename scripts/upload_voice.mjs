// Upload the verse audio made by pipeline/voice.py to the public Blob store.
//
//   AUDIO_READ_WRITE_TOKEN=... node scripts/upload_voice.mjs
//
// Sends every data/voice/<text>/*.mp3 the store does not have yet to
// audio/<text>/<file>, and writes web/data/audio.json with the store's address,
// which turns on the Listen button. File names carry a hash of their audio, so
// a file already in the store is the same audio and is skipped. Commit
// web/data/audio.json and web/data/*/*-voice.json afterwards.
import { list, put } from "@vercel/blob";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const token = process.env.AUDIO_READ_WRITE_TOKEN;
if (!token) { console.error("Set AUDIO_READ_WRITE_TOKEN (Vercel › Storage › the audio store, or `vercel env pull`) first."); process.exit(1); }

const have = new Map();
let cursor;
do {
  const r = await list({ prefix: "audio/", cursor, limit: 1000, token });
  r.blobs.forEach(b => have.set(b.pathname, b.url));
  cursor = r.hasMore ? r.cursor : undefined;
} while (cursor);

const src = join(ROOT, "data", "voice");
let sent = 0, skipped = 0, base = "";
for (const text of readdirSync(src)) {
  if (text === "alpa" || !statSync(join(src, text)).isDirectory()) continue;
  for (const f of readdirSync(join(src, text)).filter(f => f.endsWith(".mp3") && !f.includes(".part"))) {
    const path = `audio/${text}/${f}`;
    let url = have.get(path);
    if (url) skipped++;
    else {
      ({ url } = await put(path, readFileSync(join(src, text, f)), {
        access: "public", token, addRandomSuffix: false, allowOverwrite: true,
        contentType: "audio/mpeg", cacheControlMaxAge: 31536000,
      }));
      sent++;
      console.log(`sent ${path}`);
    }
    base = url.slice(0, url.length - path.length + "audio/".length);
  }
}
if (!base) { console.error("No audio in data/voice/: run python pipeline/voice.py first."); process.exit(1); }
writeFileSync(join(ROOT, "web", "data", "audio.json"), JSON.stringify({ base }) + "\n");
console.log(`${sent} sent, ${skipped} already there. web/data/audio.json: ${base}`);
