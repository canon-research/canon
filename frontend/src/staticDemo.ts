// Serves the read-only demo without a server (VITE_STATIC_DEMO=1): GET /api/... is answered from the JSON files that
// backend/scripts/build_static_demo.py wrote to public/demo-data. File name rule: <path>[~<query>].json
import type * as T from './types';

const BASE = (import.meta.env.BASE_URL || '/').replace(/\/?$/, '/') + 'demo-data/';
const READ_ONLY = 'This is a read-only demo. Install Canon to use your own corpus.';
const DISABLED = 'disabled in demo: outside services, AI and settings are switched off in the read-only demo.';
const DEFAULT_QUERY = 'min_events=1&top=60&rank=events&self=false';
const BLOCKED = ['/integrations', '/discover', '/zotero', '/harvest'];

const cache = new Map<string, Promise<unknown>>();
function load<R>(file: string): Promise<R> {
  let p = cache.get(file);
  if (!p) {
    p = fetch(BASE + file).then(async (r) => {
      if (!r.ok) throw new Error(`${r.status === 404 ? 404 : r.status}: not available in the static demo`);
      // A missing file is answered with index.html (the SPA fallback in _redirects), not a 404.
      const text = await r.text();
      try { return JSON.parse(text); } catch { throw new Error('404: not available in the static demo'); }
    });
    p.catch(() => cache.delete(file));
    cache.set(file, p);
  }
  return p as Promise<R>;
}

export async function staticHandle(method: string, pathAndQuery: string): Promise<unknown> {
  if (method !== 'GET') throw new Error(`403: ${READ_ONLY}`);
  const [path, query = ''] = pathAndQuery.split('?');
  if (BLOCKED.some((b) => path.startsWith(b)) || path.endsWith('/candidates')) throw new Error(`403: ${DISABLED}`);
  if (path === '/meta') return { demo: true };
  if (path === '/search') return search(new URLSearchParams(query));
  let m = path.match(/^\/thinkers\/(\d+)\/universe$/);
  if (m && query !== DEFAULT_QUERY) return universe(await load<EventsFile>(`thinkers/${m[1]}/events.json`), new URLSearchParams(query));
  m = path.match(/^\/thinkers\/(\d+)\/ledger\/(\d+)$/);
  if (m && query !== DEFAULT_QUERY) return ledger(await load<EventsFile>(`thinkers/${m[1]}/events.json`), Number(m[2]), new URLSearchParams(query));
  return load(path.replace(/^\//, '') + (query ? '~' + query : '') + '.json');
}

// ---------------------------------------------------------------- universe & ledger, computed from the full event list
interface Ev extends T.LedgerEvent { work_id: number; person_id: number }
interface EventsFile {
  thinker: { id: number; name: string; person_id: number; texts: number };
  persons: Record<string, { name: string; variants: string[] }>;
  cited_works: Record<string, { title: string; year: number | null }>;
  works: Record<string, { title: string; year: number | null; kind: T.Kind }>;
  events: Ev[];
}
const LOCS = ['in_text', 'footnote', 'endnote', 'reference_list'];
const FORMS = ['explicit', 'parenthetical', 'not_named'];

function csv(v: string | null, allowed?: string[]): string[] | null {
  if (!v) return null;
  const vals = v.split(',').map((x) => x.trim()).filter((x) => x && (!allowed || allowed.includes(x)));
  return vals.length ? vals : null;
}
function select(f: EventsFile, q: URLSearchParams, self: boolean): Ev[] {
  const yf = parseInt(q.get('year_from') || '', 10), yt = parseInt(q.get('year_to') || '', 10);
  const kinds = csv(q.get('kinds')), locs = csv(q.get('locations'), LOCS), forms = csv(q.get('forms'), FORMS);
  return f.events.filter((e) => {
    const w = f.works[e.work_id];
    if (yf && !(w.year != null && w.year >= yf)) return false;
    if (yt && !(w.year != null && w.year <= yt)) return false;
    if (kinds && !kinds.includes(w.kind)) return false;
    if (locs && !locs.includes(e.location)) return false;
    if (forms && !forms.includes(e.form)) return false;
    if (!self && e.person_id === f.thinker.person_id) return false;
    return true;
  }).sort((a, b) => a.id - b.id);
}
const count = (xs: string[]) => xs.reduce<Record<string, number>>((o, x) => { o[x] = (o[x] || 0) + 1; return o; }, {});

function universe(f: EventsFile, q: URLSearchParams): T.Universe {
  const minEvents = Math.max(1, parseInt(q.get('min_events') || '1', 10) || 1);
  const top = Math.max(1, Math.min(parseInt(q.get('top') || '60', 10) || 60, 2000));
  const rank = q.get('rank') === 'texts' ? 'texts' : 'events';
  const rows = select(f, q, q.get('self') === 'true');
  const per = new Map<number, { events: number; texts: Set<number>; years: number[]; works: Set<number>; locations: string[]; forms: string[] }>();
  for (const e of rows) {
    let p = per.get(e.person_id);
    if (!p) per.set(e.person_id, p = { events: 0, texts: new Set(), years: [], works: new Set(), locations: [], forms: [] });
    p.events++; p.texts.add(e.work_id);
    const y = f.works[e.work_id].year;
    if (y) p.years.push(y);
    if (e.cited_work_id) p.works.add(e.cited_work_id);
    p.locations.push(e.location); p.forms.push(e.form);
  }
  const eligible = [...per.entries()].filter(([, d]) => d.events >= minEvents);
  const key = (d: { events: number; texts: Set<number> }) => rank === 'texts' ? [d.texts.size, d.events] : [d.events, d.texts.size];
  const chosen = eligible.sort(([, a], [, b]) => { const x = key(a), y = key(b); return y[0] - x[0] || y[1] - x[1]; }).slice(0, top);
  return {
    thinker: { id: f.thinker.id, name: f.thinker.name, texts: f.thinker.texts },
    totals: { persons: per.size, eligible: eligible.length, events: rows.length, shown: chosen.length },
    persons: chosen.map(([id, d]) => ({
      id, name: f.persons[id]?.name ?? '?', events: d.events, texts: d.texts.size,
      first_year: d.years.length ? Math.min(...d.years) : null, last_year: d.years.length ? Math.max(...d.years) : null,
      works_cited: d.works.size, deepest: 'not_assessed', locations: count(d.locations), forms: count(d.forms),
    })),
  } as unknown as T.Universe;
}

function ledger(f: EventsFile, pid: number, q: URLSearchParams): T.Ledger {
  const person = f.persons[pid];
  if (!person) throw new Error('404: person not found');
  const rows = select(f, q, true).filter((e) => e.person_id === pid)
    .sort((a, b) => ((f.works[a.work_id].year || 0) - (f.works[b.work_id].year || 0)) || a.work_id - b.work_id || a.page - b.page || a.id - b.id);
  const cited = new Map<number, { events: number; texts: Set<number> }>();
  const texts = new Map<number, { work_id: number; title: string; year: number | null; kind: T.Kind; events: T.LedgerEvent[] }>();
  let unattributed = 0;
  for (const e of rows) {
    if (e.cited_work_id) {
      let c = cited.get(e.cited_work_id);
      if (!c) cited.set(e.cited_work_id, c = { events: 0, texts: new Set() });
      c.events++; c.texts.add(e.work_id);
    } else unattributed++;
    const w = f.works[e.work_id];
    let t = texts.get(e.work_id);
    if (!t) texts.set(e.work_id, t = { work_id: e.work_id, title: w.title, year: w.year, kind: w.kind, events: [] });
    const { work_id: _w, person_id: _p, ...ev } = e; void _w; void _p;
    t.events.push(ev as T.LedgerEvent);
  }
  const citedList = [...cited.entries()].map(([id, d]) => ({
    id, title: f.cited_works[id].title, year: f.cited_works[id].year, events: d.events, texts: d.texts.size, engagement: 'not_assessed',
  })).sort((a, b) => b.events - a.events || b.texts - a.texts);
  return {
    thinker: { id: f.thinker.id, name: f.thinker.name }, person: { id: pid, name: person.name, variants: person.variants },
    events: rows.length, places: new Set(rows.map((e) => `${e.work_id}:${e.page}`)).size, texts: texts.size,
    locations: count(rows.map((e) => e.location)), forms: count(rows.map((e) => e.form)),
    cited_works: citedList, unattributed_events: unattributed,
    citing_texts: [...texts.values()].sort((a, b) => ((a.year || 0) - (b.year || 0)) || a.title.localeCompare(b.title)),
  } as unknown as T.Ledger;
}

// ---------------------------------------------------------------- search (FTS5-like: quotes, OR, -exclude, word*)
interface SearchIndex {
  works: Record<string, { title: string; year: number | null; kind: T.Kind; thinker_id: number; thinker: string }>;
  pages: [number, number, string | null, string][];
}
interface Tok { t: string; s: number; e: number }
const norm = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
function tokenize(text: string): Tok[] {
  const out: Tok[] = [];
  for (const m of text.matchAll(/[\p{L}\p{N}]+/gu)) out.push({ t: norm(m[0]), s: m.index!, e: m.index! + m[0].length });
  return out;
}
interface Phrase { toks: string[]; prefix: boolean }
function phrase(s: string): Phrase | null {
  const prefix = s.endsWith('*');
  const toks = tokenize(s.replace(/\*+$/, '')).map((x) => x.t);
  return toks.length ? { toks, prefix } : null;
}
function parseQuery(q: string) {
  const groups: Phrase[][] = [[]];
  const excl: Phrase[] = [];
  const phrases: Phrase[] = [];
  for (const m of q.matchAll(/(-?)"([^"]+)"|(\S+)/g)) {
    const [, neg, quoted, word] = m;
    if (quoted) { const p = phrase(quoted); if (p) (neg ? excl : phrases).push(p); }
    else if (word === 'OR') { if (groups[groups.length - 1].length) groups.push([]); }
    else if (word.startsWith('-') && word.length > 1) { const p = phrase(word.slice(1)); if (p) excl.push(p); }
    else { const p = phrase(word); if (p) groups[groups.length - 1].push(p); }
  }
  while (groups.length && !groups[groups.length - 1].length) groups.pop();
  if (phrases.length) { if (!groups.length) groups.push([]); groups[groups.length - 1].push(...phrases); }
  return { groups, excl };
}
function matches(toks: Tok[], p: Phrase): [number, number][] {
  const hits: [number, number][] = [];
  const n = p.toks.length;
  for (let i = 0; i + n <= toks.length; i++) {
    let ok = true;
    for (let j = 0; j < n && ok; j++) ok = j === n - 1 && p.prefix ? toks[i + j].t.startsWith(p.toks[j]) : toks[i + j].t === p.toks[j];
    if (ok) hits.push([i, i + n - 1]);
  }
  return hits;
}
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#x27;');

function snippet(text: string, toks: Tok[], ranges: [number, number][]): string {
  const WIN = 40;
  ranges.sort((a, b) => a[0] - b[0]);
  const first = ranges.length ? ranges[0][0] : 0;
  const a = Math.max(0, Math.min(first - 12, toks.length - WIN)), b = Math.min(toks.length - 1, a + WIN - 1);
  const from = toks.length ? toks[a].s : 0, to = toks.length ? toks[b].e : text.length;
  let html = '', pos = from;
  for (const [i, j] of ranges) {
    if (i < a || j > b || toks[i].s < pos) continue;
    html += esc(text.slice(pos, toks[i].s).replace(/\s+/g, ' ')) + '<mark>' + esc(text.slice(toks[i].s, toks[j].e)) + '</mark>';
    pos = toks[j].e;
  }
  html += esc(text.slice(pos, to).replace(/\s+/g, ' '));
  return (a > 0 ? '… ' : '') + html + (b < toks.length - 1 ? ' …' : '');
}

async function search(p: URLSearchParams): Promise<T.SearchResponse> {
  const q = (p.get('q') || '').trim();
  const thinker = p.get('thinker_id'), kind = p.get('kind'), limit = Math.min(parseInt(p.get('limit') || '50', 10) || 50, 500);
  const none = { q, total: 0, results: [] };
  if (!q) return none;
  const { groups, excl } = parseQuery(q);
  if (!groups.length) return none;
  const idx = await load<SearchIndex>('search-index.json');
  const scored: { score: number; r: T.SearchResult }[] = [];
  const docs = idx.pages.map(([wid, page, printed, text]) => ({ wid, page, printed, text, toks: tokenize(text) }))
    .filter((d) => { const w = idx.works[d.wid]; return (!thinker || w.thinker_id === Number(thinker)) && (!kind || w.kind === kind); });
  const avg = docs.reduce((s, d) => s + d.toks.length, 0) / (docs.length || 1);
  for (const d of docs) {
    if (excl.some((x) => matches(d.toks, x).length)) continue;
    let best: { ranges: [number, number][]; score: number } | null = null;
    for (const g of groups) {
      const hits = g.map((x) => matches(d.toks, x));
      if (hits.some((h) => !h.length)) continue;
      // crude bm25-like score: term frequency, length-normalised
      const score = hits.reduce((s, h) => s + (h.length * 2.2) / (h.length + 1.2 * (0.25 + 0.75 * d.toks.length / avg)), 0);
      if (!best || score > best.score) best = { ranges: hits.flat(), score };
      else best.ranges.push(...hits.flat());
    }
    if (!best) continue;
    const w = idx.works[d.wid];
    scored.push({ score: best.score, r: { work_id: d.wid, title: w.title, year: w.year, kind: w.kind, thinker_id: w.thinker_id, thinker: w.thinker, page: d.page, printed_page: d.printed, snippet: snippet(d.text, d.toks, best.ranges) } });
  }
  scored.sort((a, b) => b.score - a.score);
  return { q, total: scored.length, results: scored.slice(0, limit).map((x) => x.r) };
}
