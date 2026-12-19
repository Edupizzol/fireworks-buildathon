const DEFAULT_BACKEND_URL = 'http://127.0.0.1:8000';

/** Build-time backend origin. `same-origin` is used by the single-origin container build. */
export function resolveBackendUrl(configured: string | undefined): string {
  const value = configured?.trim();
  if (value === 'same-origin' || value === '/') {
    return typeof window === 'undefined' ? DEFAULT_BACKEND_URL : window.location.origin;
  }
  return value || DEFAULT_BACKEND_URL;
}

export const backendUrl = resolveBackendUrl(import.meta.env?.VITE_BACKEND_URL);
