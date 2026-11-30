#!/usr/bin/env node
/**
 * Add or change UI strings in en, hi and kn, and record the hi/kn text as machine-written in reviewed.json (so the
 * pipeline never overwrites it, and a native speaker can review it later).
 *   node tools/i18n/add-keys.mjs keys.json
 * keys.json = { "a.b.c": { "en": "...", "hi": "...", "kn": "..." }, ... }. A key with plural forms is written as
 * "a.b.c_one" and "a.b.c_other". Existing keys are replaced.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const keys = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
for (const lang of ['en', 'hi', 'kn']) {
  const file = `${ROOT}/app/src/i18n/locales/${lang}.json`;
  const data = JSON.parse(fs.readFileSync(file, 'utf8'));
  for (const [key, vals] of Object.entries(keys)) {
    if (typeof vals[lang] !== 'string') throw new Error(`${key}: missing ${lang}`);
    const parts = key.split('.');
    let o = data;
    for (const p of parts.slice(0, -1)) o = o[p] ??= {};
    o[parts.at(-1)] = vals[lang];
  }
  fs.writeFileSync(file, `${JSON.stringify(data, null, 2)}\n`);
}
const metaFile = `${ROOT}/tools/i18n/reviewed.json`;
const meta = JSON.parse(fs.readFileSync(metaFile, 'utf8'));
for (const lang of ['hi', 'kn']) {
  const set = new Set(meta[lang].machine);
  for (const k of Object.keys(keys)) set.add(k);
  meta[lang].machine = [...set].sort();
}
fs.writeFileSync(metaFile, `${JSON.stringify(meta, null, 2)}\n`);
console.log('added', Object.keys(keys).length, 'keys');
