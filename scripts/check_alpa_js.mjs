// Check web/alpa.js's port of Alpa's text reader against the Python original.
//
//   node scripts/check_alpa_js.mjs expected.json [more.json ...]
//
// Each file is a JSON list of [text, ids, weights] made with alpa/text.py's
// phonemize (ids null when it raised). Prints the texts where the two differ.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const Alpa = createRequire(import.meta.url)("../web/alpa.js");
let n = 0, bad = 0;
for (const file of process.argv.slice(2)) {
  for (const [text, ids, weight] of JSON.parse(readFileSync(file, "utf8"))) {
    n++;
    let got = null;
    try { got = Alpa.phonemize(text); } catch (e) { got = null; }
    const same = ids === null ? got === null : got && JSON.stringify(got.ids) === JSON.stringify(ids) && JSON.stringify(got.weight) === JSON.stringify(weight);
    if (!same && bad++ < 20) console.log("differs:", JSON.stringify(text), "\n  py:", JSON.stringify(ids), "\n  js:", JSON.stringify(got && got.ids));
  }
}
console.log(`${n} texts, ${bad} differ`);
process.exit(bad ? 1 : 0);
