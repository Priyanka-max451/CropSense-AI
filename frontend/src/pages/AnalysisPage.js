import React, { useState, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import axios from 'axios';
import { MapPin, Upload, CheckCircle, AlertCircle, ArrowLeft, Image as Img, FlaskConical } from 'lucide-react';
import { useI18n, translateBackendError } from '../i18n/LanguageContext';
import { apiUrl, describeApiError, MAX_UPLOAD_MB, requireApiBackend } from '../api';

const PREDICT_ENDPOINT = apiUrl('/predict');
const SOIL_FIELDS = [['soil_n', 'ana.nLabel', 0, 2000, 1], ['soil_p', 'ana.pLabel', 0, 1000, 1],
                     ['soil_k', 'ana.kLabel', 0, 3000, 1], ['soil_ph', 'ana.phLabel', 3, 11, 0.1]];

const STEPS = [
  { key:'gps',     label:'analysis.stepGps' },
  { key:'cnn',     label:'analysis.stepCnn' },
  { key:'weather', label:'analysis.stepWeather' },
  { key:'soil',    label:'analysis.stepSoil' },
  { key:'ml',      label:'analysis.stepMl' },
];

export default function AnalysisPage({ onResult, onBack }) {
  const { t } = useI18n();
  const [coords,   setCoords]   = useState(null);
  const [file,     setFile]     = useState(null);
  const [preview,  setPreview]  = useState(null);
  const [locSt,    setLocSt]    = useState('idle'); // idle|loading|done|error
  const [steps,    setSteps]    = useState({gps:'idle',cnn:'idle',weather:'idle',soil:'idle',ml:'idle'});
  const [running,  setRunning]  = useState(false);
  const [err,      setErr]      = useState('');
  const [drag,     setDrag]     = useState(false);
  const [locationName, setLocationName] = useState('');
  const [manualLocation, setManualLocation] = useState('');
  const [manualLocLoading, setManualLocLoading] = useState(false);
  const [showManual, setShowManual] = useState(false);
  const [imageErr, setImageErr] = useState('');
  const [missing,  setMissing]  = useState(null);   // {feature: reason} from a 422 missing_inputs response
  const [showSoilTest, setShowSoilTest] = useState(false);
  const [soilTest, setSoilTest] = useState({ soil_n: '', soil_p: '', soil_k: '', soil_ph: '' });
  const [includeFruits, setIncludeFruits] = useState(false);
  const inputRef = useRef();

  const setStep = (k,v) => setSteps(s=>({...s,[k]:v}));

  // Reverse geocoding: convert lat/lon to location name
  const fetchLocationName = async (lat, lon) => {
    try {
      const response = await axios.get(
        `https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}`,
        { timeout: 5000 }
      );
      const address = response.data?.address;
      if (address) {
        const parts = [
          address.village || address.suburb,
          address.city,
          address.state,
          address.country
        ].filter(Boolean);
        return parts.join(', ');
      }
      return `${lat.toFixed(4)}, ${lon.toFixed(4)}`;
    } catch {
      return `${lat.toFixed(4)}, ${lon.toFixed(4)}`;
    }
  };

  // Forward geocoding: convert location name to lat/lon
  const searchLocation = async (name) => {
    if (!name.trim()) {
      setImageErr(t('errors.enterLocation'));
      return;
    }
    setManualLocLoading(true);
    setImageErr('');
    try {
      const response = await axios.get(
        `https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(name)}&limit=1`,
        { timeout: 5000 }
      );
      if (!response.data || response.data.length === 0) {
        setImageErr(t('errors.locationNotFound'));
        setManualLocLoading(false);
        return;
      }
      const result = response.data[0];
      const lat = parseFloat(result.lat);
      const lon = parseFloat(result.lon);
      const locName = result.display_name;
      setCoords({ lat, lon });
      setLocationName(locName);
      setLocSt('done');
      setShowManual(false);
      setManualLocation('');
    } catch (e) {
      setImageErr(t('errors.searchFailed'));
    }
    setManualLocLoading(false);
  };

  const detectLoc = () => {
    setLocSt('loading'); setErr('');
    if (!navigator.geolocation) { setLocSt('error'); setErr(t('errors.geoUnsupported')); return; }
    
    const timeoutId = setTimeout(() => {
      setLocSt('error'); 
      setErr(t('errors.geoTimeout'));
    }, 10000);
    
    navigator.geolocation.getCurrentPosition(
      async p => { 
        clearTimeout(timeoutId);
        const lat = p.coords.latitude;
        const lon = p.coords.longitude;
        setCoords({lat, lon});
        const locName = await fetchLocationName(lat, lon);
        setLocationName(locName);
        setLocSt('done');
        setShowManual(false);
      },
      (error) => { 
        clearTimeout(timeoutId);
        setLocSt('error'); 
        const msg = error.code === 1 ? t('errors.geoDenied') : t('errors.geoFailed');
        setErr(msg);
      }
    );
  };

  const handleFile = f => {
    if (!f) return;
    if (!['image/jpeg','image/png','image/jpg'].includes(f.type)) { setImageErr(t('err.unsupported_format')); return; }
    if (f.size > MAX_UPLOAD_MB * 1024 * 1024) { setImageErr(t('err.file_too_large', { mb: MAX_UPLOAD_MB })); return; }
    if (f.size === 0) { setImageErr(t('err.empty_file')); return; }
    setFile(f); setPreview(URL.createObjectURL(f)); setImageErr(''); setErr('');
  };

  const runAnalysis = async () => {
    if (!coords) { setErr(t('errors.needLocation')); return; }
    if (!file)   { setErr(t('errors.needImage')); return; }
    setRunning(true); setErr(''); setImageErr(''); setMissing(null);
    // Honest progress: location is known; everything else runs on the server in one request.
    setSteps({gps:'done',cnn:'active',weather:'active',soil:'active',ml:'active'});

    try {
      const fd = new FormData();
      requireApiBackend();
      fd.append('image', file);
      fd.append('latitude',  coords.lat);
      fd.append('longitude', coords.lon);
      fd.append('include_fruits', includeFruits);
      if (locationName) fd.append('location_name', locationName.slice(0, 300));
      Object.entries(soilTest).forEach(([k, v]) => { if (String(v).trim() !== '') fd.append(k, v); });

      const res = await axios.post(PREDICT_ENDPOINT, fd, { timeout: 120000 });
      setSteps({gps:'done',cnn:'done',weather:'done',soil:'done',ml:'done'});
      await delay(300);
      onResult({ ...res.data, latitude: coords.lat, longitude: coords.lon, location_name: locationName || res.data.location });
    } catch(e) {
      const { code, message, missing: miss } = describeApiError(e, t);
      const shown = translateBackendError(message, t);
      const imageCodes = ['unsupported_format','file_too_large','empty_file','invalid_image','non_soil_image','low_confidence'];
      if (code === 'missing_inputs') {
        setMissing(miss);
        setShowSoilTest(true);
        setErr(shown);
      } else if (imageCodes.includes(code)) {
        setImageErr(shown);
      } else {
        setErr(shown);
      }
      // Mark the stage that failed; reset the others that never completed.
      const failed = imageCodes.includes(code) ? ['cnn'] : code === 'missing_inputs' ? ['weather','soil'] : ['ml'];
      setSteps(s => Object.fromEntries(Object.entries(s).map(([k,v]) => [k, v === 'active' ? (failed.includes(k) ? 'error' : 'idle') : v])));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div style={{minHeight:'100vh',background:'radial-gradient(ellipse 70% 50% at 50% 0%,#052e16,#050a05)',padding:'40px 24px',display:'flex',flexDirection:'column',alignItems:'center'}}>
      <style>{`@keyframes spin{to{transform:rotate(360deg)}}`}</style>

      <motion.button initial={{opacity:0}} animate={{opacity:1}} onClick={onBack} disabled={running}
        style={{alignSelf:'flex-start',display:'flex',alignItems:'center',gap:6,background:'rgba(255,255,255,0.05)',border:'1px solid rgba(255,255,255,0.1)',borderRadius:8,padding:'7px 14px',cursor:running?'not-allowed':'pointer',color:'#86efac',fontSize:13,fontFamily:'var(--font-b)',marginBottom:36}}
      >
        <ArrowLeft size={13}/> {t('common.back')}
      </motion.button>

      <motion.h2 initial={{opacity:0,y:-16}} animate={{opacity:1,y:0}}
        style={{fontFamily:'var(--font-h)',fontSize:'1.9rem',fontWeight:800,letterSpacing:'-0.02em',marginBottom:6,textAlign:'center'}}
      >{t('analysis.title')}</motion.h2>
      <p style={{color:'#6b7280',marginBottom:40,textAlign:'center'}}>{t('analysis.sub')}</p>

      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(290px,1fr))',gap:18,maxWidth:900,width:'100%'}}>

        {/* Location */}
        <Card delay={0.05}>
          <Row><MapPin size={18} color="#4ade80"/><SectionTitle>{t('analysis.liveLocation')}</SectionTitle></Row>
          {coords && (
            <motion.div initial={{opacity:0}} animate={{opacity:1}}
              style={{background:'rgba(74,222,128,0.07)',border:'1px solid rgba(74,222,128,0.2)',borderRadius:10,padding:'10px 14px',marginBottom:14,fontSize:'0.82rem',color:'#86efac',fontFamily:'monospace',lineHeight:1.8}}
            >
              {locationName && <div style={{marginBottom:8,fontSize:'0.9rem',color:'#a3e635',fontFamily:'var(--font-b)'}}>{locationName}</div>}
              {t('analysis.lat')}: {coords.lat.toFixed(6)}<br/>{t('analysis.lon')}: {coords.lon.toFixed(6)}
            </motion.div>
          )}
          <GreenBtn onClick={detectLoc} disabled={locSt==='loading'} done={locSt==='done'} error={locSt==='error'}>
            {locSt==='loading'&&<Spin/>}{locSt==='done'&&<CheckCircle size={15}/>}{locSt==='idle'&&<MapPin size={15}/>}{locSt==='error'&&<AlertCircle size={15} color="#f87171"/>}
            {locSt==='loading'?t('analysis.detecting'):locSt==='done'?t('analysis.detected'):t('analysis.detect')}
          </GreenBtn>
          <button 
            onClick={() => setShowManual(!showManual)}
            style={{width:'100%',marginTop:10,padding:'8px',borderRadius:8,border:'1px solid rgba(248,188,36,0.3)',background:'rgba(248,188,36,0.05)',color:'#fbbf24',fontSize:'0.8rem',fontWeight:600,cursor:'pointer',fontFamily:'var(--font-b)',transition:'all 0.2s'}}
          >
            {showManual ? t('analysis.hideSearch') : t('analysis.showSearch')}
          </button>
          <AnimatePresence>
            {showManual && (
              <motion.div initial={{opacity:0,height:0}} animate={{opacity:1,height:'auto'}} exit={{opacity:0,height:0}} style={{marginTop:12,display:'flex',flexDirection:'column',gap:8}}>
                <input 
                  type="text" 
                  placeholder={t('analysis.searchPlaceholder')} 
                  value={manualLocation} 
                  onChange={e => setManualLocation(e.target.value)}
                  onKeyPress={e => e.key === 'Enter' && searchLocation(manualLocation)}
                  style={{width:'100%',padding:'8px 12px',borderRadius:8,border:'1px solid rgba(255,255,255,0.1)',background:'rgba(255,255,255,0.03)',color:'#86efac',fontFamily:'var(--font-b)',fontSize:'0.85rem'}}
                />
                <button 
                  onClick={() => searchLocation(manualLocation)}
                  disabled={manualLocLoading}
                  style={{width:'100%',padding:'8px',borderRadius:8,border:'none',background:'linear-gradient(135deg,#4ade80,#16a34a)',color:'#050a05',fontWeight:600,cursor:manualLocLoading?'not-allowed':'pointer',fontFamily:'var(--font-b)',fontSize:'0.85rem',display:'flex',alignItems:'center',justifyContent:'center',gap:6}}
                >
                  {manualLocLoading && <Spin/>}
                  {manualLocLoading ? t('analysis.searching') : t('analysis.search')}
                </button>
              </motion.div>
            )}
          </AnimatePresence>
        </Card>

        {/* Image upload */}
        <Card delay={0.1}>
          <Row><Img size={18} color="#4ade80"/><SectionTitle>{t('analysis.soilImage')}</SectionTitle></Row>
          <div
            onDrop={e=>{e.preventDefault();setDrag(false);handleFile(e.dataTransfer.files[0])}}
            onDragOver={e=>{e.preventDefault();setDrag(true)}}
            onDragLeave={()=>setDrag(false)}
            onClick={()=>inputRef.current?.click()}
            style={{border:`2px dashed ${drag?'#4ade80':'rgba(255,255,255,0.12)'}`,borderRadius:12,overflow:'hidden',minHeight:130,display:'flex',alignItems:'center',justifyContent:'center',cursor:'pointer',transition:'border-color 0.2s',padding:preview?0:24,textAlign:'center'}}
          >
            {preview
              ? <img src={preview} alt="soil" style={{width:'100%',maxHeight:170,objectFit:'cover',display:'block'}}/>
              : <div><Upload size={26} color="#4ade80" style={{margin:'0 auto 10px'}}/><p style={{color:'#6b7280',fontSize:'0.82rem'}}>{t('analysis.dragDrop')}<br/><span style={{fontSize:'0.72rem'}}>{t('ana.maxSize', { mb: MAX_UPLOAD_MB })}</span></p></div>
            }
          </div>
          <input ref={inputRef} type="file" accept="image/jpeg,image/png" style={{display:'none'}} onChange={e=>handleFile(e.target.files[0])}/>
          {file&&<p style={{marginTop:8,fontSize:'0.75rem',color:'#6b7280',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>{file.name}</p>}
          {imageErr&&<p style={{marginTop:8,fontSize:'0.75rem',color:'#f87171'}}>{imageErr}</p>}
        </Card>

        {/* Optional soil test values */}
        <Card delay={0.12} style={{gridColumn:'1/-1'}}>
          <button type="button" onClick={() => setShowSoilTest(v => !v)} aria-expanded={showSoilTest}
            style={{display:'flex',alignItems:'center',gap:8,background:'none',border:'none',color:'#f0fdf4',cursor:'pointer',padding:0,fontFamily:'var(--font-h)',fontWeight:700,fontSize:'1rem'}}>
            <FlaskConical size={18} color="#4ade80"/> {t('ana.soilTestTitle')} <span aria-hidden="true" style={{color:'#6b7280',fontWeight:400}}>{showSoilTest ? '▲' : '▼'}</span>
          </button>
          {showSoilTest && (
            <div style={{marginTop:14}}>
              <p style={{color:'#9ca3af',fontSize:'0.8rem',marginBottom:12,lineHeight:1.5}}>{t('ana.soilTestHelp')}</p>
              <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(160px,1fr))',gap:12}}>
                {SOIL_FIELDS.map(([key, label, min, max, step]) => (
                  <label key={key} style={{display:'flex',flexDirection:'column',gap:6,fontSize:'0.78rem',color:'#cbd5e1'}}>
                    {t(label)}
                    <input type="number" inputMode="decimal" min={min} max={max} step={step} value={soilTest[key]}
                      onChange={e => setSoilTest(s => ({ ...s, [key]: e.target.value }))}
                      style={{padding:'8px 10px',borderRadius:8,border:'1px solid rgba(255,255,255,0.15)',background:'rgba(255,255,255,0.04)',color:'#f0fdf4',fontSize:'0.9rem'}}/>
                  </label>
                ))}
              </div>
            </div>
          )}
          <label style={{display:'flex',alignItems:'center',gap:8,marginTop:14,fontSize:'0.8rem',color:'#cbd5e1',cursor:'pointer'}}>
            <input type="checkbox" checked={includeFruits} onChange={e => setIncludeFruits(e.target.checked)}/> {t('ana.includeFruits')}
          </label>
        </Card>

        {/* Pipeline */}
        <Card delay={0.15} style={{gridColumn:'1/-1'}}>
          <SectionTitle style={{marginBottom:16}}>{t('analysis.pipelineStatus')}</SectionTitle>
          <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(180px,1fr))',gap:'4px 24px'}}>
            {STEPS.map((s,i)=>{
              const st = steps[s.key];
              const c = st==='done'?'#4ade80':st==='active'?'#f0fdf4':st==='error'?'#f87171':'#374151';
              return (
                <div key={s.key} style={{display:'flex',alignItems:'center',gap:10,padding:'8px 0',borderBottom:'1px solid rgba(255,255,255,0.04)'}}>
                  <div style={{width:28,height:28,borderRadius:'50%',border:`2px solid ${c}`,display:'flex',alignItems:'center',justifyContent:'center',fontSize:12,fontWeight:700,color:c,flexShrink:0,transition:'all 0.3s'}}>
                    {st==='done'?'✓':st==='error'?'✗':i+1}
                  </div>
                  <span style={{fontSize:'0.85rem',color:c,transition:'color 0.3s'}}>{t(s.label)}</span>
                  {st==='active'&&<div style={{marginLeft:'auto',width:14,height:14,border:'2px solid #4ade80',borderTopColor:'transparent',borderRadius:'50%',animation:'spin 0.8s linear infinite'}}/>}
                </div>
              );
            })}
          </div>
          {running && <p role="status" style={{marginTop:12,fontSize:'0.78rem',color:'#9ca3af'}}>{t('ana.working')}</p>}
        </Card>
      </div>

      <AnimatePresence>
        {(err || imageErr) && (
          <motion.div initial={{opacity:0,y:8}} animate={{opacity:1,y:0}} exit={{opacity:0}}
            style={{marginTop:18,maxWidth:900,width:'100%',background:'rgba(239,68,68,0.1)',border:'1px solid rgba(239,68,68,0.3)',borderRadius:12,padding:'12px 16px',color:'#fca5a5',fontSize:'0.85rem',display:'flex',gap:8,alignItems:'flex-start'}}
          >
            <AlertCircle size={15} style={{flexShrink:0,marginTop:1}}/>
            <div role="alert">
              <div>{err || imageErr}</div>
              {missing && (
                <>
                  <ul style={{margin:'6px 0 6px 18px'}}>
                    {Object.entries(missing).map(([k, v]) => <li key={k}><strong>{k}</strong>: {v}</li>)}
                  </ul>
                  <div style={{color:'#fde68a'}}>{t('err.missing_hint')}</div>
                </>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <motion.button
        initial={{opacity:0,y:16}} animate={{opacity:1,y:0}} transition={{delay:0.25}}
        whileHover={!running?{scale:1.04,boxShadow:'0 0 44px rgba(74,222,128,0.38)'}:{}}
        whileTap={!running?{scale:0.97}:{}}
        onClick={runAnalysis} disabled={running}
        style={{marginTop:32,padding:'15px 56px',fontSize:'1rem',fontFamily:'var(--font-h)',fontWeight:700,letterSpacing:'0.04em',
          color: running?'#86efac':'#050a05',
          background: running?'rgba(74,222,128,0.12)':'linear-gradient(135deg,#4ade80,#16a34a)',
          border: running?'1px solid rgba(74,222,128,0.3)':'none',
          borderRadius:999, cursor: running?'not-allowed':'pointer',
          display:'flex', alignItems:'center', gap:10,
          boxShadow: running?'none':'0 4px 24px rgba(74,222,128,0.28)',
        }}
      >
        {running&&<Spin/>}
        {running ? t('analysis.analysing') : t('analysis.run')}
      </motion.button>
    </div>
  );
}

// ── Helpers ──────────────────────────────────────────────────────────────────
const delay = ms => new Promise(r=>setTimeout(r,ms));
const Card = ({children,delay:d=0,style={}}) => (
  <motion.div initial={{opacity:0,y:20}} animate={{opacity:1,y:0}} transition={{delay:d}}
    style={{background:'rgba(255,255,255,0.04)',border:'1px solid rgba(255,255,255,0.08)',borderRadius:18,padding:24,...style}}
  >{children}</motion.div>
);
const Row = ({children}) => <div style={{display:'flex',alignItems:'center',gap:8,marginBottom:16}}>{children}</div>;
const SectionTitle = ({children,style={}}) => <h3 style={{fontFamily:'var(--font-h)',fontWeight:700,fontSize:'1rem',...style}}>{children}</h3>;
const Spin = () => <div style={{width:16,height:16,border:'2px solid #4ade80',borderTopColor:'transparent',borderRadius:'50%',animation:'spin 0.8s linear infinite'}}/>;
const GreenBtn = ({children,onClick,disabled,done,error}) => (
  <button onClick={onClick} disabled={disabled}
    style={{marginTop:14,width:'100%',padding:'11px',borderRadius:10,border:'none',cursor:disabled?'not-allowed':'pointer',fontFamily:'var(--font-h)',fontWeight:600,fontSize:'0.88rem',display:'flex',alignItems:'center',justifyContent:'center',gap:8,transition:'all 0.2s',
      background: done?'rgba(74,222,128,0.13)':'linear-gradient(135deg,#4ade80,#16a34a)',
      color: done?'#4ade80':'#050a05',
    }}
  >{children}</button>
);
