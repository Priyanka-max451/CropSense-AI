import React from 'react';
import { motion } from 'framer-motion';
import { ChevronLeft, Sparkles, BarChart3, ThumbsUp, AlertTriangle } from 'lucide-react';
import { useI18n } from '../i18n/LanguageContext';

const fu = (d = 0) => ({ initial: { opacity: 0, y: 16 }, animate: { opacity: 1, y: 0 }, transition: { delay: d, duration: 0.45 } });
const card = { background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 18, padding: 22 };
const confColor = p => (p >= 0.5 ? '#4ade80' : p >= 0.2 ? '#fbbf24' : '#fb923c');
const inRange = c => (c.explanation?.factors || []).filter(f => f.status === 'within');
const outRange = c => (c.explanation?.factors || []).filter(f => f.status === 'below' || f.status === 'above');

function Row({ label, values, header }) {
  return (
    <div role="row" style={{ display: 'grid', gridTemplateColumns: `minmax(120px,1.3fr) repeat(${values.length},minmax(110px,1fr))`, gap: 12,
      alignItems: 'start', padding: '12px 16px', borderTop: header ? 'none' : '1px solid rgba(255,255,255,0.07)' }}>
      <div role="rowheader" style={{ color: '#9ca3af', fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.06em' }}>{label}</div>
      {values.map((v, i) => (
        <div role="cell" key={i} style={{ color: header ? '#f0fdf4' : '#e5e7eb', fontWeight: header ? 800 : 500, fontSize: '0.85rem', lineHeight: 1.45 }}>{v}</div>
      ))}
    </div>
  );
}

export default function CropComparisonDashboard({ result, onBack }) {
  const i18n = useI18n();
  const { t } = i18n;
  if (!result || !Array.isArray(result.crops) || result.crops.length === 0) return null;

  const crops = [...result.crops].sort((a, b) => b.confidence - a.confidence).slice(0, 3);
  const best = crops[0];
  const soilName = i18n.soil(result.soil_type);
  const na = <span style={{ color: '#6b7280' }}>{t('res.notAvailable')}</span>;
  const list = (items, empty) => items.length
    ? <ul style={{ margin: 0, paddingLeft: 16 }}>{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
    : <span style={{ color: '#6b7280' }}>{empty}</span>;

  const bestFit = best.explanation?.soil_compatibility?.level;

  return (
    <div style={{ minHeight: '100vh', background: 'radial-gradient(ellipse 65% 45% at 50% 0%,#052e16,#050a05)', padding: '36px 18px 90px' }}>
      <div style={{ maxWidth: 1180, margin: '0 auto' }}>
        <motion.div {...fu(0)} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 16, marginBottom: 28 }}>
          <div>
            <h1 style={{ fontFamily: 'var(--font-h)', fontSize: 'clamp(1.8rem,3vw,2.6rem)', fontWeight: 800, color: '#f8fafc', margin: 0 }}>{t('compare.title')}</h1>
            <p style={{ marginTop: 10, color: '#cbd5e1', maxWidth: 640, fontSize: '0.95rem', lineHeight: 1.6 }}>{t('compare.sub')}</p>
          </div>
          <button type="button" onClick={onBack}
            style={{ display: 'flex', alignItems: 'center', gap: 8, background: 'rgba(15,23,42,0.9)', border: '1px solid rgba(74,222,128,0.25)', borderRadius: 12, padding: '11px 18px', color: '#f8fafc', fontSize: '0.9rem', fontWeight: 700, cursor: 'pointer' }}>
            <ChevronLeft size={16} /> {t('compare.backToResults')}
          </button>
        </motion.div>

        {/* Confidence chart: real model output for the three crops shown */}
        <motion.div {...fu(0.05)} style={{ ...card, marginBottom: 18 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 800, marginBottom: 14 }}>
            <BarChart3 size={16} color="#4ade80" /> {t('cmp.chartTitle')}
          </div>
          <div style={{ display: 'grid', gap: 10 }}>
            {crops.map(c => {
              const pct = Math.round(c.confidence * 100);
              return (
                <div key={c.name} style={{ display: 'grid', gridTemplateColumns: 'minmax(90px,140px) 1fr 48px', gap: 12, alignItems: 'center' }}>
                  <span style={{ fontSize: '0.85rem', color: '#e5e7eb' }}>{i18n.crop(c.name)}</span>
                  <div style={{ background: 'rgba(255,255,255,0.08)', borderRadius: 999, height: 12, overflow: 'hidden' }}
                       role="img" aria-label={`${i18n.crop(c.name)} ${pct}%`}>
                    <div style={{ width: `${pct}%`, height: '100%', background: confColor(c.confidence), borderRadius: 999 }} />
                  </div>
                  <span style={{ fontSize: '0.85rem', fontWeight: 700, color: confColor(c.confidence), textAlign: 'right' }}>{pct}%</span>
                </div>
              );
            })}
          </div>
          <p style={{ fontSize: '0.72rem', color: '#9ca3af', marginTop: 12 }}>{t('res.confHelp')}</p>
        </motion.div>

        {/* Comparison table */}
        <motion.div {...fu(0.1)} style={{ ...card, padding: 0, overflowX: 'auto', marginBottom: 18 }}>
          <div role="table" style={{ minWidth: 560 }}>
            <Row header label={t('compare.parameter')} values={crops.map(c => i18n.crop(c.name))} />
            <Row label={t('compare.confScore')} values={crops.map(c => `${Math.round(c.confidence * 100)}% · ${t(`match.${c.confidence_level}`)}`)} />
            <Row label={t('cmp.soilFit')} values={crops.map(c => {
              const sc = c.explanation?.soil_compatibility;
              return sc ? t(`res.soilFit_${sc.level}`, { soil: soilName }) : na;
            })} />
            <Row label={t('cmp.inRange')} values={crops.map(c => `${inRange(c).length} / ${(c.explanation?.factors || []).length}`)} />
            <Row label={t('compare.waterReq')} values={crops.map(c => (c.water_need ? i18n.level(c.water_need) : na))} />
            <Row label={t('result.season')} values={crops.map(c => (c.season ? i18n.season(c.season) : na))} />
            <Row label={t('cmp.yield')} values={crops.map(() => na)} />
            <Row label={t('cmp.msp')} values={crops.map(c => (c.msp
              ? <span>₹{c.msp.value.toLocaleString('en-IN')}<div style={{ fontSize: '0.68rem', color: '#6b7280' }}>{c.msp.commodity}, {c.msp.season}</div></span>
              : na))} />
            <Row label={<span style={{ display: 'flex', gap: 6, alignItems: 'center' }}><ThumbsUp size={12} />{t('cmp.advantages')}</span>}
              values={crops.map(c => list(inRange(c).map(f => `${f.label} ${f.value}${f.unit ? ' ' + f.unit : ''}`), t('cmp.noAdv')))} />
            <Row label={<span style={{ display: 'flex', gap: 6, alignItems: 'center' }}><AlertTriangle size={12} />{t('cmp.limitations')}</span>}
              values={crops.map(c => list(outRange(c).map(f => `${f.label} ${t(`res.${f.status}`)} ${f.typical_min}–${f.typical_max}${f.unit ? ' ' + f.unit : ''}`), t('cmp.noLimits')))} />
          </div>
        </motion.div>

        {/* Summary computed from the data above, not a fixed claim */}
        <motion.div {...fu(0.15)} style={card}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
            <Sparkles size={18} color="#4ade80" />
            <span style={{ fontWeight: 800 }}>{t('cmp.finalTitle')}</span>
          </div>
          <p style={{ color: '#e5e7eb', lineHeight: 1.7, margin: 0 }}>
            {t('cmp.finalText', {
              name: i18n.crop(best.name), p: Math.round(best.confidence * 100), inRange: inRange(best).length,
              soilFit: bestFit ? t(`cmp.${bestFit}`) : t('res.notAvailable'), soil: soilName,
            })}
          </p>
          <p style={{ color: '#9ca3af', fontSize: '0.75rem', marginTop: 12 }}>{t('res.disclaimer')}</p>
        </motion.div>
      </div>
    </div>
  );
}
