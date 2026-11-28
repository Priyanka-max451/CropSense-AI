import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { Thermometer, Droplets, CloudRain, MapPin, Leaf, RefreshCw, FlaskConical, Sprout, TrendingUp, Printer,
         Download, Info, AlertTriangle, Database, ChevronDown, ChevronUp } from 'lucide-react';
import { printReport, downloadPDF } from '../reportUtils';
import { useI18n } from '../i18n/LanguageContext';

const fu = (d=0) => ({initial:{opacity:0,y:20},animate:{opacity:1,y:0},transition:{delay:d,duration:0.5,ease:[0.22,1,0.36,1]}});
const confColor = p => p >= 0.5 ? '#4ade80' : p >= 0.2 ? '#fbbf24' : '#fb923c';
const card = {background:'rgba(255,255,255,0.04)',border:'1px solid rgba(255,255,255,0.08)',borderRadius:14};
const fmtTime = (ts, i18n) => { try { return i18n.formatDate(ts); } catch { return ts; } };

function Chip({ label, color }) {
  return <span style={{display:'inline-block',whiteSpace:'nowrap',fontSize:10,fontWeight:700,letterSpacing:'0.07em',textTransform:'uppercase',color,background:`${color}18`,border:`1px solid ${color}40`,borderRadius:999,padding:'3px 10px'}}>{label}</span>;
}

function Metric({ icon, label, value, unit, color, note }) {
  return (
    <div style={{...card,padding:'16px 18px'}}>
      <div style={{display:'flex',alignItems:'center',gap:6,color,fontSize:'0.7rem',fontWeight:600,textTransform:'uppercase',letterSpacing:'0.08em',marginBottom:8}}>{icon} {label}</div>
      <div style={{fontFamily:'var(--font-h)',fontSize:'1.5rem',fontWeight:800,color:'#f0fdf4',lineHeight:1}}>
        {value}<span style={{fontSize:'0.8rem',color:'#9ca3af',marginLeft:4,fontFamily:'var(--font-b)',fontWeight:400}}>{unit}</span>
      </div>
      {note && <div style={{fontSize:'0.68rem',color:'#9ca3af',marginTop:6,lineHeight:1.4}}>{note}</div>}
    </div>
  );
}

function CropCard({ crop, rank, soilName, unvalidated }) {
  const i18n = useI18n();
  const { t } = i18n;
  const [open, setOpen] = useState(rank === 1);
  const conf = Math.round(crop.confidence * 100);
  const color = confColor(crop.confidence);
  const ex = crop.explanation || {};
  const sc = ex.soil_compatibility;
  const wf = ex.weather_suitability;
  const msp = crop.msp;

  return (
    <motion.div {...fu(0.3 + rank * 0.06)}
      style={{...card,borderRadius:18,padding:22,position:'relative',overflow:'hidden',border:`1px solid ${rank===1?'rgba(74,222,128,0.35)':'rgba(255,255,255,0.08)'}`}}>
      {unvalidated
        ? <div style={{position:'absolute',top:0,right:0,background:'#7f1d1d',color:'#fecaca',fontSize:10,fontWeight:800,letterSpacing:'0.07em',padding:'4px 12px',borderBottomLeftRadius:10,textTransform:'uppercase'}}>{t('res.unvalidatedBadge')}</div>
        : rank===1&&<div style={{position:'absolute',top:0,right:0,background:'#16a34a',color:'#f0fdf4',fontSize:10,fontWeight:800,letterSpacing:'0.07em',padding:'4px 12px',borderBottomLeftRadius:10,textTransform:'uppercase'}}>{t('result.topPick')}</div>}

      <div style={{display:'flex',alignItems:'flex-start',justifyContent:'space-between',gap:12,marginBottom:14}}>
        <div>
          <div style={{fontSize:11,color:'#9ca3af',marginBottom:4}}>#{rank}</div>
          <h3 style={{fontFamily:'var(--font-h)',fontWeight:800,fontSize:'1.3rem',marginBottom:6}}>{i18n.crop(crop.name)}</h3>
          <Chip label={t(`match.${crop.confidence_level}`)} color={color}/>
        </div>
        <div style={{textAlign:'right',flexShrink:0}} title={t('res.confHelp')}>
          <div style={{fontFamily:'var(--font-h)',fontWeight:800,fontSize:'1.6rem',color}}>{conf}%</div>
          <div style={{fontSize:10,color:'#9ca3af',display:'flex',alignItems:'center',gap:3,justifyContent:'flex-end'}}>
            {t('common.confidence')} <Info size={11} aria-label={t('res.confHelp')}/>
          </div>
          {crop.raw_model_probability != null && (
            <div style={{fontSize:10,color:'#6b7280',marginTop:2}}>{t('res.rawProb', { p: (crop.raw_model_probability * 100).toFixed(1) })}</div>
          )}
        </div>
      </div>

      <div style={{height:4,background:'rgba(255,255,255,0.07)',borderRadius:4,marginBottom:16,overflow:'hidden'}} aria-hidden="true">
        <div style={{height:'100%',width:`${conf}%`,background:color,borderRadius:4}}/>
      </div>

      <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:'10px 16px',marginBottom:14}}>
        {[
          [t('result.season'), crop.season ? i18n.season(crop.season) : t('res.notAvailable')],
          [t('result.water'), crop.water_need ? i18n.level(crop.water_need) : t('res.notAvailable')],
          [t('res.msp'), msp ? t('res.mspValue', { v: msp.value.toLocaleString('en-IN') }) : t('res.notAvailable'), msp ? `${msp.commodity} · ${msp.season}` : null],
          [t('result.yield'), t('res.notAvailable'), t('res.yieldNA')],
        ].map(([k, v, sub]) => (
          <div key={k}>
            <div style={{fontSize:10,color:'#9ca3af',textTransform:'uppercase',letterSpacing:'0.06em',marginBottom:3}}>{k}</div>
            <div style={{fontSize:'0.85rem',color:'#f0fdf4',fontWeight:500}}>{v}</div>
            {sub && <div style={{fontSize:'0.66rem',color:'#6b7280',marginTop:2}}>{sub}</div>}
          </div>
        ))}
      </div>

      <button type="button" onClick={() => setOpen(o => !o)} aria-expanded={open}
        style={{display:'flex',alignItems:'center',gap:6,background:'none',border:'none',color:'#86efac',cursor:'pointer',padding:0,fontSize:'0.8rem',fontWeight:700}}>
        {open ? <ChevronUp size={14}/> : <ChevronDown size={14}/>} {t('res.why')}
      </button>
      {open && (
        <div style={{marginTop:10,fontSize:'0.78rem',color:'#cbd5e1',lineHeight:1.5}}>
          <p style={{marginBottom:8}}>{ex.summary}</p>
          {sc && <p style={{marginBottom:6}}><strong>{t('res.soilFit')}:</strong> {t(`res.soilFit_${sc.level}`, { soil: soilName })}</p>}
          {wf && <p style={{marginBottom:8}}>{t('res.weatherFit', { m: wf.matched, n: wf.of })}</p>}
          <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.72rem'}}>
            <tbody>
              {(ex.factors || []).map(f => (
                <tr key={f.feature} style={{borderTop:'1px solid rgba(255,255,255,0.06)'}}>
                  <td style={{padding:'4px 0',color:'#9ca3af'}}>{f.label}</td>
                  <td style={{padding:'4px 6px',textAlign:'right'}}>{f.value ?? '—'} {f.unit}</td>
                  <td style={{padding:'4px 0',textAlign:'right',color:'#6b7280'}}>{f.typical_min}–{f.typical_max}</td>
                  <td style={{padding:'4px 0 4px 8px',textAlign:'right',fontWeight:700,color:f.status==='within'?'#4ade80':'#fbbf24'}}>{t(`res.${f.status}`, null, f.status)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p style={{marginTop:8,fontSize:'0.68rem',color:'#6b7280'}}>{t('res.guidance')}</p>
        </div>
      )}
    </motion.div>
  );
}

const STATUS_COLOR = { supported: '#4ade80', caution: '#fbbf24', qualified: '#fb923c', blocked: '#f87171' };
const SEV_COLOR = { none: '#4ade80', moderate: '#fbbf24', severe: '#fb923c', extreme: '#f87171', missing: '#9ca3af' };

function StatusBanner({ assessment }) {
  const { t } = useI18n();
  if (!assessment) return null;
  const c = STATUS_COLOR[assessment.status] || '#9ca3af';
  return (
    <motion.div {...fu(0.08)} role="status"
      style={{...card,background:`${c}12`,border:`1px solid ${c}55`,padding:'12px 18px',marginBottom:16,display:'flex',gap:12,alignItems:'flex-start'}}>
      <span style={{flexShrink:0,background:`${c}22`,color:c,borderRadius:8,padding:'4px 10px',fontSize:'0.72rem',fontWeight:800,textTransform:'uppercase',letterSpacing:'0.05em'}}>
        {t(`res.status_${assessment.status}`)}
      </span>
      <div style={{fontSize:'0.82rem',color:'#e5e7eb',lineHeight:1.5}}>{assessment.message}</div>
    </motion.div>
  );
}

function InputTable({ assessment }) {
  const { t } = useI18n();
  if (!assessment?.features) return null;
  return (
    <div style={{overflowX:'auto',marginBottom:10}}>
      <table style={{width:'100%',borderCollapse:'collapse',fontSize:'0.76rem',minWidth:560}}>
        <thead>
          <tr style={{color:'#9ca3af',textAlign:'left'}}>
            {[t('res.colInput'), t('res.colValue'), t('res.colRange'), t('res.colStatus'), t('res.colSource')].map(h =>
              <th key={h} scope="col" style={{padding:'6px 8px 6px 0',fontWeight:600}}>{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {assessment.features.map(f => (
            <tr key={f.feature} style={{borderTop:'1px solid rgba(255,255,255,0.06)'}}>
              <td style={{padding:'6px 8px 6px 0',color:'#e5e7eb'}}>{t(`res.feat_${f.feature}`, null, f.feature)}</td>
              <td style={{padding:'6px 8px 6px 0',color:'#f0fdf4',fontWeight:600}}>{f.value ?? '—'} {f.unit}</td>
              <td style={{padding:'6px 8px 6px 0',color:'#9ca3af'}}>{f.training_min}–{f.training_max}</td>
              <td style={{padding:'6px 8px 6px 0',fontWeight:700,color:SEV_COLOR[f.severity]}}>{t(`res.sev_${f.severity}`, null, f.severity)}</td>
              <td style={{padding:'6px 0',color:'#cbd5e1'}}>{f.source_label}{f.source_detail && <div style={{fontSize:'0.66rem',color:'#6b7280'}}>{f.source_detail}</div>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SourceRow({ label, value, sub }) {
  return (
    <div style={{display:'grid',gridTemplateColumns:'minmax(110px,160px) 1fr',gap:12,padding:'8px 0',borderTop:'1px solid rgba(255,255,255,0.06)'}}>
      <div style={{fontSize:'0.75rem',color:'#9ca3af'}}>{label}</div>
      <div style={{fontSize:'0.78rem',color:'#e5e7eb'}}>{value}{sub && <div style={{fontSize:'0.68rem',color:'#6b7280',marginTop:2}}>{sub}</div>}</div>
    </div>
  );
}

export default function ResultPage({ result, onReset, onCompare }) {
  const i18n = useI18n();
  const { t } = i18n;
  const [showUnvalidated, setShowUnvalidated] = useState(false);
  if (!result) return null;
  const soilName = i18n.soil(result.soil_type);
  const npkKind = result.npk_source_type === 'user_soil_test' ? t('res.npkUser')
    : result.npk_is_measured ? t('res.npkMeasured') : t('res.npkProxy');
  // The status banner already shows the compatibility message; don't repeat it in the list.
  const warnings = (result.warnings || []).filter(w => w !== result.input_assessment?.message);
  const blocked = result.recommendation_status === 'blocked';
  const shownCrops = blocked ? (showUnvalidated ? result.unvalidated_crops || [] : []) : result.crops || [];

  return (
    <div style={{minHeight:'100vh',background:'radial-gradient(ellipse 60% 40% at 50% 0%,#052e16,#050a05)',padding:'40px 20px 90px'}}>
      <div style={{maxWidth:1080,margin:'0 auto'}}>

        {/* Header */}
        <motion.div {...fu(0)} style={{display:'flex',alignItems:'flex-start',justifyContent:'space-between',flexWrap:'wrap',gap:16,marginBottom:28}}>
          <div>
            <div style={{display:'flex',alignItems:'center',gap:6,color:'#4ade80',fontSize:'0.78rem',fontWeight:600,marginBottom:8}}>
              <MapPin size={13}/> {result.location_name || result.location}
              <span style={{color:'#6b7280',fontWeight:400}}>· {Number(result.latitude).toFixed(4)}, {Number(result.longitude).toFixed(4)}</span>
            </div>
            <h1 style={{fontFamily:'var(--font-h)',fontSize:'clamp(1.8rem,4vw,2.4rem)',fontWeight:800,letterSpacing:'-0.02em',lineHeight:1.1}}>{t('result.title')}</h1>
          </div>
          <div style={{display:'flex',gap:10,flexWrap:'wrap'}}>
            {[
              [<Printer size={13}/>, t('result.print'), () => printReport(result, i18n)],
              [<Download size={13}/>, t('result.pdf'), () => downloadPDF(result, i18n)],
              [<TrendingUp size={13}/>, t('result.compare'), onCompare, !(result.crops || []).length],
              [<RefreshCw size={13}/>, t('result.newAnalysis'), onReset],
            ].map(([icon, label, fn, disabled]) => (
              <button key={label} type="button" onClick={fn} disabled={disabled} title={disabled ? t('res.compareDisabled') : undefined}
                style={{display:'flex',alignItems:'center',gap:7,background:'rgba(74,222,128,0.08)',border:'1px solid rgba(74,222,128,0.28)',borderRadius:10,padding:'9px 16px',cursor:disabled?'not-allowed':'pointer',opacity:disabled?0.45:1,color:'#bbf7d0',fontSize:'0.85rem',fontFamily:'var(--font-h)',fontWeight:600}}>
                {icon} {label}
              </button>
            ))}
          </div>
        </motion.div>

        {/* Soil classification */}
        <motion.div {...fu(0.06)} style={{...card,background:'rgba(74,222,128,0.06)',border:'1px solid rgba(74,222,128,0.18)',padding:'14px 20px',marginBottom:16}}>
          <div style={{display:'flex',alignItems:'center',gap:14,flexWrap:'wrap'}}>
            <Sprout size={18} color="#4ade80"/>
            <span style={{fontFamily:'var(--font-h)',fontWeight:700}}>{t('result.soilType')}: {soilName}</span>
            <span style={{fontSize:'0.82rem',color:'#9ca3af'}}>{t('result.cnnConfidence')}: {Math.round(result.soil_confidence*100)}%</span>
            {result.soil_alternatives?.length > 0 && (
              <span style={{fontSize:'0.78rem',color:'#9ca3af'}}>
                {t('res.soilAlternatives')}: {result.soil_alternatives.map(a => `${i18n.soil(a.soil_type)} ${Math.round(a.probability*100)}%`).join(', ')}
              </span>
            )}
          </div>
          {result.soil_low_confidence && (
            <div style={{marginTop:8,fontSize:'0.78rem',color:'#fde68a',display:'flex',gap:6,alignItems:'center'}}>
              <AlertTriangle size={13}/> {t('res.soilLowConf')}
            </div>
          )}
        </motion.div>

        <StatusBanner assessment={result.input_assessment}/>

        {/* Warnings */}
        {warnings.length > 0 && (
          <motion.div {...fu(0.1)} role="note" style={{...card,background:'rgba(245,158,11,0.07)',border:'1px solid rgba(245,158,11,0.28)',padding:'12px 18px',marginBottom:16}}>
            <div style={{display:'flex',alignItems:'center',gap:8,color:'#f59e0b',fontSize:'0.75rem',fontWeight:800,textTransform:'uppercase',letterSpacing:'0.05em',marginBottom:6}}>
              <AlertTriangle size={14}/> {t('res.warnings')}
            </div>
            <ul style={{margin:'0 0 0 18px',fontSize:'0.8rem',color:'#fde68a',lineHeight:1.55}}>
              {warnings.map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          </motion.div>
        )}

        {/* Inputs */}
        <motion.div {...fu(0.14)} style={{...card,background:'rgba(255,255,255,0.02)',padding:18,marginBottom:16}}>
          <div style={{fontFamily:'var(--font-h)',fontWeight:800,fontSize:'0.95rem',color:'#f0fdf4',marginBottom:12}}>{t('result.factors')}</div>
          <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(170px,1fr))',gap:12}}>
            <Metric icon={<Leaf size={13}/>} label={t('result.nitrogen')} value={result.N} unit="kg/ha" color="#4ade80" note={npkKind}/>
            <Metric icon={<FlaskConical size={13}/>} label={t('result.phosphorus')} value={result.P} unit="kg/ha" color="#a3e635" note={npkKind}/>
            <Metric icon={<Leaf size={13}/>} label={t('result.potassium')} value={result.K} unit="kg/ha" color="#fbbf24" note={npkKind}/>
            <Metric icon={<FlaskConical size={13}/>} label={t('result.soilPh')} value={result.ph} unit="" color="#fb923c"
              note={result.ph_is_user_supplied ? t('res.npkUser') : `SoilGrids ${result.ph_depth || ''}`}/>
            <Metric icon={<Thermometer size={13}/>} label={t('result.temperature')} value={result.temperature} unit="°C" color="#f97316"/>
            <Metric icon={<Droplets size={13}/>} label={t('result.humidity')} value={result.humidity} unit="%" color="#38bdf8"/>
            <Metric icon={<CloudRain size={13}/>} label={t('res.rainRecent')} value={result.rainfall} unit="mm" color="#818cf8"
              note={[t('res.rainRecentNote'),
                     result.rain_last_1h_mm != null && t('res.rainCurrent', { v: result.rain_last_1h_mm }),
                     result.rain_forecast_7d_mm != null && t('res.rainForecast', { v: result.rain_forecast_7d_mm })].filter(Boolean).join(' · ')}/>
          </div>
        </motion.div>

        {/* Recommendations */}
        <motion.h2 {...fu(0.24)} style={{fontFamily:'var(--font-h)',fontSize:'1.3rem',fontWeight:800,margin:'24px 0 6px'}}>
          <TrendingUp size={18} style={{verticalAlign:'middle',marginRight:8,color:'#4ade80'}}/>{t('result.recommended')}
        </motion.h2>
        <p style={{fontSize:'0.78rem',color:'#9ca3af',marginBottom:14,maxWidth:760}}>{t('res.confHelp')}</p>
        {blocked && (
          <div role="alert" style={{...card,border:'1px solid rgba(248,113,113,0.45)',background:'rgba(248,113,113,0.08)',padding:'14px 18px',marginBottom:14}}>
            <div style={{fontWeight:800,color:'#fca5a5',marginBottom:6}}>{t('res.withheldTitle')}</div>
            <div style={{fontSize:'0.8rem',color:'#fecaca',lineHeight:1.5,marginBottom:10}}>{t('res.withheldText')}</div>
            <button type="button" onClick={() => setShowUnvalidated(v => !v)} aria-expanded={showUnvalidated}
              style={{background:'transparent',border:'1px solid rgba(248,113,113,0.5)',color:'#fecaca',borderRadius:8,padding:'7px 12px',cursor:'pointer',fontSize:'0.8rem',fontWeight:700}}>
              {showUnvalidated ? t('res.hideUnvalidated') : t('res.showUnvalidated')}
            </button>
          </div>
        )}
        {shownCrops.length > 0 && (
          <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(290px,1fr))',gap:14,marginBottom:24,
            ...(blocked ? {outline:'2px dashed rgba(248,113,113,0.5)',outlineOffset:6,borderRadius:18} : {})}}>
            {shownCrops.map((c,i) => <CropCard key={c.name} crop={c} rank={i+1} soilName={soilName} unvalidated={blocked}/>)}
          </div>
        )}

        {/* Data sources */}
        <motion.div {...fu(0.4)} style={{...card,padding:18,marginBottom:20}}>
          <div style={{display:'flex',alignItems:'center',gap:8,fontFamily:'var(--font-h)',fontWeight:800,fontSize:'0.95rem',marginBottom:6}}>
            <Database size={15} color="#4ade80"/> {t('res.sources')}
          </div>
          <InputTable assessment={result.input_assessment}/>
          <SourceRow label={t('res.weatherSrc')} value={result.weather_source || t('res.notAvailable')}
            sub={result.weather_retrieved_at && t('res.retrieved', { time: fmtTime(result.weather_retrieved_at, i18n) })}/>
          <SourceRow label={t('res.rainSrc')} value={result.rainfall_definition}
            sub={[result.rainfall_source, result.rain_last_1h_mm != null && t('res.perHour', { v: result.rain_last_1h_mm })].filter(Boolean).join(' · ')}/>
          <SourceRow label={t('res.phSrc')} value={result.ph_source}
            sub={result.soil_retrieved_at && t('res.retrieved', { time: fmtTime(result.soil_retrieved_at, i18n) })}/>
          <SourceRow label={t('res.npkSrc')} value={`${npkKind}${result.npk_reference_place ? ` — ${result.npk_reference_place}, ${result.npk_district}` : ''}`}
            sub={[result.npk_source_note, result.npk_distance_km != null && t('res.distance', { km: result.npk_distance_km }), result.npk_unit].filter(Boolean).join(' · ')}/>
        </motion.div>

        <p style={{textAlign:'center',fontSize:'0.75rem',color:'#9ca3af',lineHeight:1.6,maxWidth:760,margin:'0 auto'}}>{t('res.disclaimer')}</p>
      </div>
    </div>
  );
}
