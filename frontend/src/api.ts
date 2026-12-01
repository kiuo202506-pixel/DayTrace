let _globalDemoMode: boolean =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('demo') === '1';

export function setGlobalDemoMode(active: boolean): void {
  _globalDemoMode = active;
}

export function isGlobalDemoMode(): boolean {
  return _globalDemoMode;
}

export async function apiFetch<T = any>(url: string, options?: RequestInit): Promise<T> {
  let finalUrl = url;
  const headers = new Headers(options?.headers || {});
  if (_globalDemoMode) {
    headers.set('X-DayTrace-Demo', '1');
    if (finalUrl.startsWith('/api/') && !/[?&]demo=/.test(finalUrl)) {
      finalUrl += (finalUrl.includes('?') ? '&' : '?') + 'demo=1';
    }
  }
  const res = await fetch(finalUrl, { ...options, headers });
  if (!res.ok) {
    let detail = `请求失败 (${res.status})`;
    try {
      const err = await res.json();
      detail = err.detail || JSON.stringify(err);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

/* Global Single-Stream Audio Coordinator (Prevents Ghost / Overlapping Audio Across Views & Modals) */
const PAUSE_EVENT = 'daytrace:exclusive-audio';

export function notifyExclusiveAudioPlay(sourceId: string): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(PAUSE_EVENT, { detail: { sourceId } }));
  }
}

export function subscribeExclusiveAudio(sourceId: string, onPauseRequested: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  const handler = (e: Event) => {
    const src = (e as CustomEvent<{ sourceId?: string }>).detail?.sourceId;
    if (src !== sourceId) {
      onPauseRequested();
    }
  };
  window.addEventListener(PAUSE_EVENT, handler);
  return () => window.removeEventListener(PAUSE_EVENT, handler);
}

export function formatDurationClock(ms: number): string {
  const sec = Math.max(Math.round((ms || 0) / 1000), 0);
  const h = Math.floor(sec / 3600);
  const m = String(Math.floor((sec % 3600) / 60)).padStart(2, '0');
  const s = String(sec % 60).padStart(2, '0');
  return h > 0 ? `${String(h).padStart(2, '0')}:${m}:${s}` : `${m}:${s}`;
}

export function parseRelTimeToMs(timeStr?: string | null): number | null {
  if (!timeStr) return null;
  const m = timeStr.trim().match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
  if (!m) return null;
  if (m[3] != null) {
    return (parseInt(m[1], 10) * 3600 + parseInt(m[2], 10) * 60 + parseInt(m[3], 10)) * 1000;
  }
  return (parseInt(m[1], 10) * 60 + parseInt(m[2], 10)) * 1000;
}

export function computeAccessibleAccentTokens(rawHex: string, isDark: boolean): {
  accent: string;
  accentOn: string;
} {
  const clean = (rawHex || '#0071E3').trim();
  const m = clean.match(/^#?([0-9a-fA-F]{6})$/);
  if (!m) return { accent: '#0071E3', accentOn: '#FFFFFF' };
  const n = parseInt(m[1], 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  // Lift ultra-dark monochrome swatches (e.g. Graphite #27272A) in Dark Mode so contrast stays >= 7:1
  if (isDark && lum < 0.2) {
    return { accent: '#E4E4E7', accentOn: '#18181B' };
  }
  return {
    accent: `#${m[1]}`,
    accentOn: lum > 0.62 ? '#18181B' : '#FFFFFF',
  };
}

const FALLBACK_COLORS = [
  '#2563EB', // Cobalt
  '#0D9488', // Teal
  '#D97706', // Amber
  '#7C3AED', // Violet
  '#E11D48', // Rose
  '#0284C7', // Sky
];

export function resolveSpeakerColor(
  speakers: { id: string; name: string; color: string }[],
  speakerId?: string | null,
  speakerName?: string
): string {
  const found = speakers.find((s) => s.id === speakerId || s.name === speakerName);
  if (found?.color) return found.color;
  let hash = 0;
  const key = speakerName || 'unknown';
  for (let i = 0; i < key.length; i++) {
    hash = (hash * 31 + key.charCodeAt(i)) | 0;
  }
  return FALLBACK_COLORS[Math.abs(hash) % FALLBACK_COLORS.length];
}
