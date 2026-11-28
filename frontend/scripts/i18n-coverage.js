/**
 * i18n-coverage.js — reports how many English UI strings each language actually translates.
 *   node scripts/i18n-coverage.js            (from frontend/)
 * Keys missing in a language fall back to English at runtime (see LanguageContext.makeTranslator).
 * Writes ../docs/i18n_coverage.json.
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const DIR = path.join(__dirname, '..', 'src', 'i18n', 'translations');
const load = file => {
  const src = fs.readFileSync(path.join(DIR, file), 'utf8').replace(/export\s+default\s+\w+\s*;?/, '');
  const name = (src.match(/const\s+(\w+)\s*=/) || [])[1];
  const ctx = {};
  vm.runInNewContext(`${src}\nresult = ${name};`, ctx);
  return ctx.result;
};
const flatten = (obj, prefix = '') => Object.entries(obj).reduce((acc, [k, v]) =>
  (v && typeof v === 'object' ? Object.assign(acc, flatten(v, `${prefix}${k}.`)) : (acc[`${prefix}${k}`] = v, acc)), {});

const en = flatten(load('en.js'));
const enKeys = Object.keys(en);
const report = { english_keys: enKeys.length, languages: {} };
for (const file of fs.readdirSync(DIR).filter(f => /^[a-z]{2}\.js$/.test(f) && f !== 'en.js')) {
  const lang = flatten(load(file));
  const missing = enKeys.filter(k => typeof lang[k] !== 'string');
  const untranslated = enKeys.filter(k => typeof lang[k] === 'string' && lang[k] === en[k] && /[a-z]{3}/i.test(en[k]));
  const translated = enKeys.length - missing.length;
  report.languages[file.slice(0, 2)] = {
    translated, missing: missing.length, identical_to_english: untranslated.length,
    coverage_pct: Math.round((1000 * translated) / enKeys.length) / 10,
    missing_groups: [...new Set(missing.map(k => k.split('.')[0]))],
  };
}
fs.writeFileSync(path.join(__dirname, '..', '..', 'docs', 'i18n_coverage.json'), JSON.stringify(report, null, 2));
console.log(`English keys: ${enKeys.length}`);
for (const [l, r] of Object.entries(report.languages)) {
  console.log(`${l}: ${r.coverage_pct}% (${r.translated}/${enKeys.length}), missing groups: ${r.missing_groups.join(', ') || '-'}`);
}
