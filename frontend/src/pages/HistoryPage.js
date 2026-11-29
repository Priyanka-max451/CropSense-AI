import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { motion } from 'framer-motion';
import './HistoryPage.css';
import { ArrowLeft, ChevronDown, ChevronUp, FileText, LogOut, Trash2 } from 'lucide-react';
import { useI18n } from '../i18n/LanguageContext';
import { apiUrl, requireApiBackend } from '../api';
import { downloadPDF } from '../reportUtils';

const num = (v, d = 1) => (typeof v === 'number' && isFinite(v) ? v.toFixed(d) : null);
const historyApi = axios.create({ withCredentials: true });

const HistoryPage = ({ onBack }) => {
  const i18n = useI18n();
  const { t } = i18n;
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [authRequired, setAuthRequired] = useState(false);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [needsLogin, setNeedsLogin] = useState(false);
  const [loginPassword, setLoginPassword] = useState('');
  const [loginError, setLoginError] = useState('');
  const [loginSubmitting, setLoginSubmitting] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const [soilTypeFilter, setSoilTypeFilter] = useState('');
  const [cropFilter, setCropFilter] = useState('');
  const [sort, setSort] = useState('date_desc');
  const [soilTypes, setSoilTypes] = useState([]);
  const [stats, setStats] = useState(null);
  const [open, setOpen] = useState({});

  const requireLogin = useCallback(() => {
    setHistory([]);
    setStats(null);
    setIsAuthenticated(false);
    setNeedsLogin(true);
  }, []);

  const fetchAll = useCallback(async () => {
    setError(null);
    try {
      requireApiBackend();
      const session = await historyApi.get(apiUrl('/auth/session'));
      setAuthRequired(Boolean(session.data?.required));
      setIsAuthenticated(Boolean(session.data?.authenticated));
      if (session.data?.required && !session.data?.authenticated) {
        setNeedsLogin(true);
        return false;
      }
      const [h, s, st] = await Promise.all([
        historyApi.get(apiUrl('/history'), { params: { limit: 500, sort } }),
        historyApi.get(apiUrl('/history/soil-types')).catch(() => ({ data: { soil_types: [] } })),
        historyApi.get(apiUrl('/history/stats')).catch(() => ({ data: null })),
      ]);
      setHistory(Array.isArray(h.data?.history) ? h.data.history : []);
      setSoilTypes(s.data?.soil_types || []);
      setStats(st.data);
      setNeedsLogin(false);
      return true;
    } catch (err) {
      if (err.response?.status === 401) {
        requireLogin();
        setError(null);
      } else {
        setError(!err.response ? 'history.noConnect' : err.response.status >= 500 ? 'history.serverError' : 'history.loadFailed');
      }
      return false;
    } finally {
      setLoading(false);
    }
  }, [sort, requireLogin]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const login = async event => {
    event.preventDefault();
    setLoginSubmitting(true);
    setLoginError('');
    try {
      await historyApi.post(apiUrl('/auth/login'), { password: loginPassword });
      setLoginPassword('');
      setLoading(true);
      const loaded = await fetchAll();
      if (!loaded) setLoginError(t('history.loginUnavailable'));
    } catch (err) {
      setLoginError(err.response?.status === 401 ? t('history.loginFailed') : t('history.loginUnavailable'));
    } finally {
      setLoginSubmitting(false);
    }
  };

  const logout = async () => {
    try {
      await historyApi.post(apiUrl('/auth/logout'));
      requireLogin();
    } catch {
      window.alert(t('history.logoutFailed'));
    }
  };

  const filtered = history.filter(item => {
    if (searchTerm && !String(item.location || '').toLowerCase().includes(searchTerm.toLowerCase())) return false;
    if (soilTypeFilter && String(item.soil_type || '').toLowerCase() !== soilTypeFilter.toLowerCase()) return false;
    if (cropFilter && !(item.crops || []).some(c => String(c?.name || '').toLowerCase().includes(cropFilter.toLowerCase()))) return false;
    return true;
  });

  const deletePrediction = async id => {
    if (!window.confirm(t('history.confirmDelete'))) return;
    try {
      await historyApi.delete(apiUrl(`/history/${encodeURIComponent(id)}`));
      setHistory(h => h.filter(item => item.id !== id));
      fetchAll();
    } catch (err) {
      if (err.response?.status === 401) requireLogin();
      alert(t('history.deleteFailed'));
    }
  };

  const clearAll = async () => {
    if (!window.confirm(t('hist.confirmClear'))) return;
    try {
      await historyApi.delete(apiUrl('/history'), { params: { confirm: true } });
      fetchAll();
    } catch (err) {
      if (err.response?.status === 401) requireLogin();
      alert(t('history.deleteFailed'));
    }
  };

  if (loading) {
    return (
      <div className="history-page">
        <div className="history-list" aria-busy="true">
          {[0, 1, 2].map(i => <div key={i} className="history-card skeleton" style={{ height: 140 }} />)}
        </div>
      </div>
    );
  }

  if (needsLogin) {
    return (
      <div className="history-page">
        <button type="button" className="hp-btn" onClick={onBack}><ArrowLeft size={16} /> {t('common.back')}</button>
        <form className="history-login" onSubmit={login}>
          <h1>{t('history.loginTitle')}</h1>
          <p>{t('history.loginDescription')}</p>
          <label htmlFor="history-admin-password">{t('history.password')}</label>
          <input
            id="history-admin-password"
            type="password"
            autoComplete="current-password"
            required
            value={loginPassword}
            onChange={event => setLoginPassword(event.target.value)}
          />
          {loginError && <div className="error" role="alert">{loginError}</div>}
          <button type="submit" className="hp-btn" disabled={loginSubmitting}>
            {loginSubmitting ? t('history.loading') : t('history.login')}
          </button>
        </form>
      </div>
    );
  }

  if (error) {
    return (
      <div className="history-page">
        <button type="button" className="hp-btn" onClick={onBack}><ArrowLeft size={16} /> {t('common.back')}</button>
        <div className="error-container">
          <div className="error" role="alert">{t(error)}</div>
          <button type="button" className="hp-btn" onClick={() => { setLoading(true); fetchAll(); }}>{t('history.tryAgain')}</button>
        </div>
      </div>
    );
  }

  return (
    <motion.div className="history-page" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3 }}>
      <div className="history-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
          <button type="button" className="hp-btn" onClick={onBack}><ArrowLeft size={16} /> {t('common.back')}</button>
          <h1>{t('history.title')}</h1>
          {authRequired && isAuthenticated && (
            <button type="button" className="hp-btn" onClick={logout}><LogOut size={15} /> {t('history.logout')}</button>
          )}
        </div>
        {stats && (
          <div className="stats">
            {[[t('history.total'), stats.total_predictions ?? 0], [t('history.uniqueLoc'), stats.unique_locations ?? 0],
              [t('history.soilTypes'), stats.unique_soil_types ?? 0],
              [t('history.avgConf'), `${((stats.avg_soil_confidence ?? 0) * 100).toFixed(1)}%`]].map(([l, v]) => (
              <div className="stat-item" key={l}><span className="stat-label">{l}</span><span className="stat-value">{v}</span></div>
            ))}
          </div>
        )}
      </div>

      <div className="filters">
        <div className="filter-group">
          <input type="search" aria-label={t('history.searchPlaceholder')} placeholder={t('history.searchPlaceholder')}
            value={searchTerm} onChange={e => setSearchTerm(e.target.value)} className="search-input" />
        </div>
        <div className="filter-group">
          <input type="search" aria-label={t('hist.cropFilter')} placeholder={t('hist.cropFilter')}
            value={cropFilter} onChange={e => setCropFilter(e.target.value)} className="search-input" />
        </div>
        <div className="filter-group">
          <select aria-label={t('history.allSoils')} value={soilTypeFilter} onChange={e => setSoilTypeFilter(e.target.value)} className="soil-type-select">
            <option value="">{t('history.allSoils')}</option>
            {soilTypes.map(type => <option key={type} value={type}>{i18n.soil(type)}</option>)}
          </select>
        </div>
        <div className="filter-group">
          <select aria-label="sort" value={sort} onChange={e => setSort(e.target.value)} className="soil-type-select">
            <option value="date_desc">{t('hist.sortNew')}</option>
            <option value="date_asc">{t('hist.sortOld')}</option>
            <option value="crop">{t('hist.sortCrop')}</option>
          </select>
        </div>
        {history.length > 0 && (
          <button type="button" className="hp-btn danger" onClick={clearAll}><Trash2 size={14} /> {t('hist.clearAll')}</button>
        )}
      </div>

      <div className="history-list">
        {filtered.length === 0 ? (
          <div className="no-history">{history.length === 0 ? t('history.none') : t('history.noMatch')}</div>
        ) : filtered.map(p => {
          const isOpen = !!open[p.id];
          const crops = (p.crops || []).filter(c => c && typeof c === 'object').slice(0, 3);
          return (
            <div key={p.id} className="history-card">
              <div className="card-header">
                <div className="location-time">
                  <h3>{p.location || t('history.unknownLocation')}</h3>
                  <span className="timestamp">{p.timestamp ? i18n.formatDate(p.timestamp) : ''}</span>
                  {p.recommendation_status && (
                    <span className={`status-chip status-${p.recommendation_status}`}>{t(`res.status_${p.recommendation_status}`)}</span>
                  )}
                </div>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button type="button" className="icon-btn" title={t('hist.report')} aria-label={t('hist.report')} onClick={() => downloadPDF(p, i18n)}><FileText size={15} /></button>
                  <button type="button" className="delete-btn" onClick={() => deletePrediction(p.id)} title={t('history.deleteTitle')} aria-label={t('history.deleteTitle')}>×</button>
                </div>
              </div>

              <div className="card-content">
                <div className="soil-info">
                  <div className="soil-type"><span className="label">{t('history.soilType')}</span>
                    <span className="value">{p.soil_type ? i18n.soil(p.soil_type) : t('common.unknown')}</span></div>
                  <div className="confidence"><span className="label">{t('history.confidence')}</span>
                    <span className="value">{num((p.soil_confidence ?? NaN) * 100) ?? t('common.na')}%</span></div>
                </div>

                <div className="crops-section">
                  <h4>{p.crops_withheld ? t('rep.unvalidated') : t('history.recCrops')}</h4>
                  <div className="crops-list">
                    {crops.map((c, i) => (
                      <div key={i} className="crop-item">
                        <span className="crop-name">{i + 1}. {i18n.crop(c.name) || t('common.unknown')}</span>
                        <span className="crop-confidence">{num((c.confidence ?? NaN) * 100) ?? '—'}%</span>
                      </div>
                    ))}
                  </div>
                </div>

                <button type="button" className="link-btn" aria-expanded={isOpen} onClick={() => setOpen(o => ({ ...o, [p.id]: !isOpen }))}>
                  {isOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />} {isOpen ? t('hist.hide') : t('hist.details')}
                </button>

                {isOpen && (
                  <div className="details">
                    <div className="conditions">
                      {[[t('history.temperature'), num(p.temperature), '°C'], [t('history.humidity'), num(p.humidity), '%'],
                        [t('history.rainfall'), num(p.rainfall), 'mm'], [t('history.ph'), num(p.ph, 2), ''],
                        [t('hist.npk'), p.N != null ? `${p.N} / ${p.P} / ${p.K}` : null, 'kg/ha']].map(([l, v, u]) => (
                        <div className="condition-item" key={l}><span className="label">{l}</span><span className="value">{v ?? t('common.na')} {v != null ? u : ''}</span></div>
                      ))}
                    </div>
                    <div className="coordinates">
                      <span className="coord">{t('history.lat')}: {num(p.latitude, 4) ?? t('common.na')}</span>
                      <span className="coord">{t('history.lng')}: {num(p.longitude, 4) ?? t('common.na')}</span>
                    </div>
                    <div className="detail-block">
                      <strong>{t('hist.sources')}:</strong>
                      <ul>
                        {p.weather_source && <li>{t('res.weatherSrc')}: {p.weather_source}</li>}
                        {p.rainfall_definition && <li>{t('res.rainSrc')}: {p.rainfall_definition}</li>}
                        {p.ph_source && <li>{t('res.phSrc')}: {p.ph_source}</li>}
                        {p.npk_source_type && <li>{t('res.npkSrc')}: {p.npk_source_type.replace(/_/g, ' ')}{p.npk_source_note ? ` — ${p.npk_source_note}` : ''}</li>}
                      </ul>
                    </div>
                    <div className="detail-block">
                      <strong>{t('hist.warnings')}:</strong>
                      {(p.warnings || []).length ? <ul>{p.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul> : <span> {t('hist.noWarnings')}</span>}
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </motion.div>
  );
};

export default HistoryPage;
