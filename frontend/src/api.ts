import type * as T from './types';
import { mockHandle } from './mock';
import { staticHandle } from './staticDemo';

const MOCK = import.meta.env.VITE_MOCK === '1';
const STATIC = import.meta.env.VITE_STATIC_DEMO === '1';

const PROJECT_KEY = 'canon.project';
export const IS_STATIC = STATIC;
export function storedProjectId(): string | null { try { return localStorage.getItem(PROJECT_KEY); } catch { return null; } }
export function storeProjectId(id: number | null) {
  try { if (id == null) localStorage.removeItem(PROJECT_KEY); else localStorage.setItem(PROJECT_KEY, String(id)); } catch { /* ignore */ }
}

/** Every API call goes through here. The current project travels in the X-Canon-Project header. */
export async function req<R>(method: string, path: string, body?: unknown, form?: FormData): Promise<R> {
  if (STATIC) return staticHandle(method, path) as Promise<R>;
  if (MOCK) return mockHandle(method, path, body, form) as Promise<R>;
  const headers: Record<string, string> = {};
  const pid = storedProjectId();
  if (pid) headers['X-Canon-Project'] = pid;
  const token = (() => { try { return localStorage.getItem('canon.token'); } catch { return null; } })();
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const init: RequestInit = { method, headers };
  if (form) init.body = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
  const r = await fetch('/api' + path, init);
  if (r.status === 401 && !/^#\/(sharing|join|s)\b/.test(window.location.hash)) {
    window.location.hash = '#/sharing';  // multi-user mode: sign in with a token or an invite
  }
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j); } catch { /* ignore */ }
    throw new Error(`${r.status}: ${msg}`);
  }
  return r.json();
}

export function filterQuery(f: T.Filters): string {
  const p = new URLSearchParams();
  p.set('min_events', String(f.min_events));
  p.set('top', String(f.top));
  p.set('rank', f.rank);
  p.set('self', String(f.self));
  if (f.year_from) p.set('year_from', f.year_from);
  if (f.year_to) p.set('year_to', f.year_to);
  if (f.kinds.length) p.set('kinds', f.kinds.join(','));
  if (f.locations.length) p.set('locations', f.locations.join(','));
  if (f.forms.length) p.set('forms', f.forms.join(','));
  return p.toString();
}

export const api = {
  meta: () => req<{ demo: boolean }>('GET', '/meta'),
  health: () => req<T.Health>('GET', '/health'),
  ingestSample: () => req<T.IngestReport>('POST', '/ingest/sample'),
  ingestFolder: (path: string) => req<T.IngestReport>('POST', '/ingest/folder', { path }),
  ingestUpload: (fd: FormData) => req<T.IngestReport>('POST', '/ingest/upload', undefined, fd),
  thinkers: () => req<T.ThinkerSummary[]>('GET', '/thinkers'),
  allThinkers: () => req<T.ThinkerSummary[]>('GET', '/thinkers?all=true'),
  aiStatus: () => req<T.AIStatus>('GET', '/ai/status'),
  thinker: (id: number) => req<T.ThinkerStats>('GET', `/thinkers/${id}`),
  works: (id: number) => req<T.WorkSummary[]>('GET', `/thinkers/${id}/works`),
  work: (id: number) => req<T.WorkDetail>('GET', `/works/${id}`),
  page: (id: number, n: number) => req<T.PageData>('GET', `/works/${id}/pages/${n}`),
  universe: (id: number, f: T.Filters) => req<T.Universe>('GET', `/thinkers/${id}/universe?${filterQuery(f)}`),
  ledger: (id: number, pid: number, f: T.Filters) => req<T.Ledger>('GET', `/thinkers/${id}/ledger/${pid}?${filterQuery(f)}`),
  patchEvent: (id: number, body: Record<string, unknown>) => req<T.LedgerEvent>('PATCH', `/events/${id}`, body),
  search: (q: string, thinkerId?: number, kind?: string) => {
    const p = new URLSearchParams({ q, limit: '50' });
    if (thinkerId) p.set('thinker_id', String(thinkerId));
    if (kind) p.set('kind', kind);
    return req<T.SearchResponse>('GET', `/search?${p}`);
  },
  extract: (id: number, use_llm: boolean) => req<T.ExtractResult>('POST', `/thinkers/${id}/extract`, { use_llm }),
  // integrations
  integrations: () => req<T.IntegrationsState>('GET', '/integrations'),
  saveSettings: (values: Record<string, string | null>) => req<T.IntegrationsState>('PUT', '/integrations/settings', { values }),
  testSource: (name: string) => req<T.TestResult>('POST', `/integrations/${encodeURIComponent(name)}/test`),
  clearCache: () => req<{ deleted: number }>('DELETE', '/integrations/cache'),
  discover: (q: string) => req<T.DiscoverResponse>('GET', `/discover/search?${new URLSearchParams({ q, limit: '15' })}`),
  discoverGraph: (source: string, id: string, dir: 'citations' | 'references') =>
    req<T.GraphResponse>('GET', `/discover/${encodeURIComponent(source)}/works/${encodeURIComponent(id)}/${dir}?limit=25`),
  findOA: (body: { doi?: string | null; title?: string; year?: number | null; authors?: string[] }) => req<T.OAResponse>('POST', '/discover/oa', body),
  harvest: (body: { thinker: string; doi?: string | null; url?: string; title?: string; year?: number | null }) => req<T.HarvestReport>('POST', '/harvest', body),
  citedWorkCandidates: (id: number) => req<T.DiscoverResponse>('GET', `/cited-works/${id}/candidates`),
  personCandidates: (id: number) => req<T.AuthorsResponse>('GET', `/persons/${id}/candidates`),
  links: (entity: 'person' | 'cited_work' | 'work', id: number) => req<T.ExtLink[]>('GET', `/links/${entity}/${id}`),
  putLink: (entity: 'person' | 'cited_work' | 'work', id: number, body: { source: string; value: string; url?: string | null; data?: unknown }) =>
    req<T.ExtLink[]>('PUT', `/links/${entity}/${id}`, body),
};
