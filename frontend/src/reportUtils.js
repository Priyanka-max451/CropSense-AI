/**
 * reportUtils.js — printable / PDF prediction reports.
 *
 * Reports are HTML rendered in a new window and printed with the browser's own
 * print dialog ("Save as PDF"). This keeps every Indian script rendering correctly,
 * which canvas-based PDF libraries do not do without embedding large fonts.
 */
import { makeTranslator } from './i18n/LanguageContext';
import { getLanguage } from './i18n/languages';

const englishI18n = (() => {
  const t = makeTranslator('en');
  const tv = (group, raw) => (raw ? t(`${group}.${String(raw).toLowerCase().replace(/[^a-z]/g, '')}`, null, String(raw)) : raw);
  return { t, lang: 'en', meta: getLanguage('en'), crop: n => tv('crops', n), soil: n => tv('soils', n),
    level: v => tv('levels', v), season: v => tv('seasons', v), formatDate: ts => new Date(ts).toLocaleString('en-IN') };
})();

const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (v, d = 1) => (typeof v === 'number' && isFinite(v) ? v.toFixed(d) : null);

const LOGO = `<svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#15803d" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 20h10"/><path d="M10 20c5.5-2.5.8-6.4 3-10"/><path d="M9.5 9.4c1.1.8 1.8 2.2 2.3 3.7-2 .4-3.5.4-4.8-.3-1.2-.6-2.3-1.9-3-4.2 2.8-.5 4.4 0 5.5.8z"/><path d="M14.1 6a7 7 0 0 0-1.1 4c1.9-.1 3.3-.6 4.3-1.4 1-1 1.6-2.3 1.7-4.6-2.7.1-4 1-4.9 2z"/></svg>`;

export const generateReportHTML = (p, i18n = englishI18n) => {
  const { t } = i18n;
  const na = t('common.na');
  const withheld = p.recommendation_status === 'blocked' || p.crops_withheld;
  const crops = ((p.crops && p.crops.length ? p.crops : p.unvalidated_crops) ?? []).filter(c => c && typeof c === 'object');
  const assessment = p.input_assessment;
  const sevText = s => t(`res.sev_${s}`, null, s);
  const inputRows = (assessment?.features || []).map(f => `<tr>
      <td>${esc(t(`res.feat_${f.feature}`, null, f.feature))}</td><td>${esc(f.value)} ${esc(f.unit)}</td>
      <td>${esc(f.training_min)}–${esc(f.training_max)}</td><td>${esc(sevText(f.severity))}</td>
      <td>${esc(f.source_label || '')}</td></tr>`).join('');
  const val = (v, unit = '', d = 1) => { const f = fmt(v, d); return f == null ? na : `${f}${unit ? ' ' + unit : ''}`; };
  const row = (label, value) => `<tr><th>${esc(label)}</th><td>${value}</td></tr>`;
  const npkKind = p.npk_source_type === 'user_soil_test' ? t('res.npkUser') : p.npk_is_measured ? t('res.npkMeasured')
    : p.npk_source_type ? t('res.npkProxy') : na;

  const cropRows = crops.map((c, i) => {
    const sc = c.explanation?.soil_compatibility;
    const factors = c.explanation?.factors || [];
    const within = factors.filter(f => f.status === 'within').length;
    return `<tr>
      <td>${i + 1}. ${esc(i18n.crop(c.name ?? c.crop) ?? t('common.unknown'))}</td>
      <td>${fmt((c.confidence ?? NaN) * 100) ?? '—'}% (${esc(t(`match.${c.confidence_level || 'low'}`))})</td>
      <td>${sc ? esc(t(`res.soilFit_${sc.level}`, { soil: i18n.soil(p.soil_type) })) : na}</td>
      <td>${factors.length ? `${within} / ${factors.length}` : na}</td>
      <td>${c.water_need ? esc(i18n.level ? i18n.level(c.water_need) : c.water_need) : na}</td>
      <td>${c.season ? esc(i18n.season ? i18n.season(c.season) : c.season) : na}</td>
      <td>${c.msp ? `₹${esc(c.msp.value.toLocaleString('en-IN'))}/q<br><small>${esc(c.msp.commodity)}, ${esc(c.msp.season)}</small>` : esc(t('res.notAvailable'))}</td>
    </tr>`;
  }).join('');

  const explanations = crops.filter(c => c.explanation?.summary)
    .map(c => `<li><strong>${esc(i18n.crop(c.name))}:</strong> ${esc(c.explanation.summary)}</li>`).join('');
  const warnings = (p.warnings && p.warnings.length ? p.warnings : (p.ood_warning ? [p.ood_warning] : []))
    .map(w => `<li>${esc(w)}</li>`).join('');
  const alts = (p.soil_alternatives || []).map(a => `${esc(i18n.soil(a.soil_type))} ${fmt(a.probability * 100, 0)}%`).join(', ');

  return `<!DOCTYPE html>
<html lang="${i18n.meta.code}" dir="${i18n.meta.dir}">
<head>
<meta charset="UTF-8">
<title>${esc(t('report.title'))}</title>
<style>
  @page { size: A4; margin: 16mm; }
  body { font-family: Arial, 'Nirmala UI', 'Noto Sans', 'Noto Sans Devanagari', 'Noto Sans Kannada', 'Noto Sans Telugu', 'Noto Sans Tamil', 'Noto Sans Malayalam', 'Noto Sans Bengali', 'Noto Sans Gujarati', 'Noto Sans Gurmukhi', 'Noto Sans Oriya', sans-serif;
         color: #1f2937; font-size: 11.5px; line-height: 1.5; max-width: 820px; margin: 0 auto; padding: 16px; }
  header { display: flex; align-items: center; gap: 12px; border-bottom: 3px solid #15803d; padding-bottom: 10px; margin-bottom: 16px; }
  header h1 { margin: 0; font-size: 20px; color: #14532d; }
  header .meta { margin-left: auto; text-align: right; color: #4b5563; font-size: 10.5px; }
  h2 { font-size: 13.5px; color: #14532d; border-bottom: 1px solid #d1d5db; padding-bottom: 4px; margin: 18px 0 8px; }
  table { width: 100%; border-collapse: collapse; }
  .kv th { text-align: left; width: 34%; font-weight: 600; color: #374151; padding: 4px 8px 4px 0; vertical-align: top; }
  .kv td { padding: 4px 0; }
  .kv tr + tr th, .kv tr + tr td { border-top: 1px solid #f3f4f6; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 24px; }
  .crops th, .crops td { border: 1px solid #d1d5db; padding: 5px 6px; text-align: left; vertical-align: top; }
  .crops th { background: #f0fdf4; color: #14532d; font-size: 10.5px; }
  small { color: #6b7280; }
  .warn { background: #fffbeb; border: 1px solid #f59e0b; border-radius: 6px; padding: 8px 12px; color: #78350f; }
  .disclaimer { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 6px; padding: 8px 12px; color: #374151; }
  ul { margin: 4px 0 0 18px; padding: 0; }
  footer { margin-top: 20px; padding-top: 8px; border-top: 1px solid #e5e7eb; color: #6b7280; font-size: 10px; display: flex; justify-content: space-between; }
  section { break-inside: avoid; }
</style>
</head>
<body>
<header>
  ${LOGO}
  <div><h1>CropSense AI</h1><div>${esc(t('report.title'))}</div></div>
  <div class="meta">
    ${esc(t('report.generated', { date: i18n.formatDate(new Date()) }))}<br>
    ${p.timestamp ? esc(i18n.formatDate(p.timestamp)) : ''}
  </div>
</header>

<section>
  <h2>${esc(t('report.locSoil'))}</h2>
  <table class="kv">
    ${row(t('report.location'), esc(p.location_name || p.location || t('common.unknown')))}
    ${row(t('report.gps'), `${fmt(p.latitude, 6) ?? na}, ${fmt(p.longitude, 6) ?? na}`)}
    ${row(t('report.soilType'), `${esc(p.soil_type ? i18n.soil(p.soil_type) : t('common.unknown'))} — ${fmt((p.soil_confidence ?? NaN) * 100) ?? na}%`)}
    ${alts ? row(t('rep.alternatives'), alts) : ''}
  </table>
</section>

<section class="grid">
  <div>
    <h2>${esc(t('report.npkTitle'))}</h2>
    <table class="kv">
      ${row(t('report.availN'), val(p.N, 'kg/ha'))}
      ${row(t('report.availP'), val(p.P, 'kg/ha'))}
      ${row(t('report.availK'), val(p.K, 'kg/ha'))}
      ${row(t('report.npkSource'), `${esc(npkKind)}${p.npk_reference_place ? ` — ${esc(p.npk_reference_place)}, ${esc(p.npk_district)}` : ''}${p.npk_distance_km != null ? ` (${esc(p.npk_distance_km)} km)` : ''}`)}
    </table>
  </div>
  <div>
    <h2>${esc(t('report.env'))}</h2>
    <table class="kv">
      ${row(t('report.temperature'), val(p.temperature, '°C'))}
      ${row(t('report.humidity'), val(p.humidity, '%'))}
      ${row(t('res.rainRecent'), val(p.rainfall, 'mm'))}
      ${p.rain_last_1h_mm != null ? row(t('rep.rainCurrent'), val(p.rain_last_1h_mm, 'mm')) : ''}
      ${p.rain_forecast_7d_mm != null ? row(t('rep.rainForecast'), val(p.rain_forecast_7d_mm, 'mm')) : ''}
      ${row(t('report.ph'), val(p.ph, '', 2))}
      ${p.organic_carbon != null ? row(t('report.oc'), val(p.organic_carbon, p.organic_carbon_unit || 'g/kg')) : ''}
    </table>
  </div>
</section>

${p.recommendation_status ? `<section><h2>${esc(t('rep.reliability'))}</h2>
  <div class="${withheld ? 'warn' : 'disclaimer'}"><strong>${esc(t(`res.status_${p.recommendation_status}`))}:</strong>
  ${esc(assessment?.message || '')}</div></section>` : ''}

${inputRows ? `<section><h2>${esc(t('rep.inputs'))}</h2>
  <table class="crops"><thead><tr><th>${esc(t('res.colInput'))}</th><th>${esc(t('res.colValue'))}</th>
  <th>${esc(t('res.colRange'))}</th><th>${esc(t('res.colStatus'))}</th><th>${esc(t('res.colSource'))}</th></tr></thead>
  <tbody>${inputRows}</tbody></table></section>` : ''}

<section>
  <h2>${esc(withheld ? t('rep.unvalidated') : `${t('report.crops')} & ${t('rep.comparison')}`)}</h2>
  <table class="crops">
    <thead><tr><th>${esc(t('report.crop'))}</th><th>${esc(t('report.confidenceCol'))}</th><th>${esc(t('rep.soilFit'))}</th>
      <th>${esc(t('rep.inRange'))}</th><th>${esc(t('rep.water'))}</th><th>${esc(t('rep.season'))}</th><th>${esc(t('rep.msp'))}</th></tr></thead>
    <tbody>${cropRows || `<tr><td colspan="7">${na}</td></tr>`}</tbody>
  </table>
  ${explanations ? `<ul>${explanations}</ul>` : ''}
  <p><small>${esc(t('res.confHelp'))}</small></p>
</section>

${warnings ? `<section><h2>${esc(t('rep.warnings'))}</h2><div class="warn"><ul>${warnings}</ul></div></section>` : ''}

<section>
  <h2>${esc(t('rep.sources'))}</h2>
  <table class="kv">
    ${row(t('res.weatherSrc'), `${esc(p.weather_source || na)}${p.weather_retrieved_at ? ` <small>(${esc(i18n.formatDate(p.weather_retrieved_at))})</small>` : ''}`)}
    ${row(t('rep.rainfallDef'), esc(p.rainfall_definition || na))}
    ${row(t('res.phSrc'), esc(p.ph_source || na))}
    ${row(t('res.npkSrc'), esc([p.npk_source_note, p.npk_unit].filter(Boolean).join(' · ') || na))}
  </table>
</section>

<section>
  <h2>${esc(t('rep.disclaimerTitle'))}</h2>
  <div class="disclaimer">${esc(t('res.disclaimer'))}</div>
</section>

<footer><span>${esc(t('report.footer'))}</span><span>${p.id ? esc(t('report.reportId', { id: p.id })) : ''}</span></footer>
</body>
</html>`;
};

/** Opens the report and the print dialog. Returns false if the pop-up was blocked. */
const openAndPrint = (html, i18n, closeAfter) => {
  const w = window.open('', '_blank');
  if (!w) {
    alert((i18n || englishI18n).t('rep.popupBlocked'));
    return false;
  }
  w.document.open();
  w.document.write(html);
  w.document.close();
  w.focus();
  // document.write() finishes synchronously, so 'load' may already have fired; print after layout.
  setTimeout(() => {
    w.print();
    if (closeAfter) w.close();
  }, 300);
  return true;
};

export const printReport = (prediction, i18n = englishI18n) => openAndPrint(generateReportHTML(prediction, i18n), i18n, true);

/** "Download PDF": the browser print dialog with "Save as PDF" as destination. */
export const downloadPDF = (prediction, i18n = englishI18n) => openAndPrint(generateReportHTML(prediction, i18n), i18n, false);

export const generateSummaryReport = (predictions, stats) => {
  const rows = (predictions || []).map(p => `<tr>
      <td>${esc(p.timestamp ? new Date(p.timestamp).toLocaleString() : '')}</td>
      <td>${esc(p.location ?? 'Unknown')}</td>
      <td>${esc(p.soil_type ?? 'Unknown')}</td>
      <td>${fmt((p.soil_confidence ?? NaN) * 100) ?? '—'}%</td>
      <td>${esc((p.crops ?? []).map(c => c?.name).filter(Boolean).join(', '))}</td>
    </tr>`).join('');
  const html = `<!DOCTYPE html><html><head><meta charset="UTF-8"><title>CropSense AI Summary Report</title>
    <style>body{font-family:Arial,sans-serif;color:#1f2937;max-width:1000px;margin:0 auto;padding:20px}
    h1{color:#14532d}table{width:100%;border-collapse:collapse}th,td{border:1px solid #d1d5db;padding:6px 8px;text-align:left}
    th{background:#f0fdf4;color:#14532d}</style></head><body>
    <h1>CropSense AI — Summary Report</h1>
    <p>Generated ${esc(new Date().toLocaleString())} · Total predictions: ${esc(stats?.total_predictions ?? 0)}</p>
    <table><thead><tr><th>Date</th><th>Location</th><th>Soil</th><th>Soil confidence</th><th>Top crops</th></tr></thead>
    <tbody>${rows}</tbody></table></body></html>`;
  return openAndPrint(html, englishI18n, false);
};
