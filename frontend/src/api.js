/**
 * api.js — single place for the backend URL and error-message mapping.
 *
 * REACT_APP_API_URL (frontend/.env) sets the backend base URL. When it is empty the
 * app calls relative paths, which the CRA dev server proxies to http://localhost:8000
 * (see "proxy" in package.json).
 */
export const API_BASE = (process.env.REACT_APP_API_URL || '').replace(/\/+$/, '');
export const apiUrl = path => `${API_BASE}${path}`;
export const MAX_UPLOAD_MB = 8;

/**
 * Turns an axios error into a user-facing message using the backend's stable
 * error `code` (see backend/main.py). Returns { message, code, missing }.
 */
export function describeApiError(e, t) {
  const data = e?.response?.data;
  const code = data?.code;
  if (!e?.response) {
    if (e?.code === 'ECONNABORTED') return { code: 'timeout', message: t('err.timeout') };
    return { code: 'network', message: t('err.backendDown') };
  }
  if (code === 'missing_inputs') {
    return { code, message: t('err.missing_inputs'), missing: data?.detail?.missing || {} };
  }
  if (code === 'file_too_large') return { code, message: t('err.file_too_large', { mb: MAX_UPLOAD_MB }) };
  if (code && t(`err.${code}`) !== `err.${code}`) {
    // Prefer the specific backend reason for image problems (e.g. "too blurry"), it is more actionable.
    const specific = typeof data?.message === 'string' ? data.message : '';
    if (['non_soil_image', 'low_confidence'].includes(code) && specific) return { code, message: specific };
    return { code, message: t(`err.${code}`) };
  }
  const raw = data?.message ?? data?.detail ?? e?.message;
  return { code: code || 'unknown', message: typeof raw === 'string' ? raw : JSON.stringify(raw) };
}
