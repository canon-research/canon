// Mock backend, enabled with VITE_MOCK=1. Returns plausible data following docs/API.md.
import type { ExtWork, ExtAuthor, IntegrationsState, Ledger, LedgerEvent, SettingView, SourceInfo, UPerson, WorkSummary } from './types';

function rng(seed: number) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
const delay = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(v), 60));

const NAMES = ['Marx, Karl', 'Smith, Adam', 'Postan, Michael Moissey', 'Pearl, Valerie', 'Pomeranz, Kenneth', 'Wallerstein, Immanuel', 'Dobb, Maurice', 'Hilton, Rodney', 'Stone, Lawrence', 'Jones, Eric L.', 'Engels, Friedrich', 'Carlin, Wendy', 'Harvey, David', 'Tolmie, Murray', 'Russell, Conrad', 'Allen, Robert C.', 'Schmieding, Holger', 'Giersch, Herbert', 'Paqué, Karl-Heinz', 'Maddison, Angus', 'Boyer, Robert', 'Armstrong, Philip', 'Mann, Michael', 'Glyn, Andrew', 'Aglietta, Michel', 'Cooper, Frederick', 'Hatcher, John', 'Bois, Guy', 'Ashton, T. S.', 'Farnell, J. E.', 'Davis, Ralph', 'Greenspan, Alan', 'Wrigley, E. Anthony', 'Huang, Philip C. C.', 'Li, Bozhong', 'Habakkuk, John', 'Sweezy, Paul', 'Anderson, Perry', 'Thompson, E. P.', 'Hobsbawm, Eric', 'Tawney, R. H.', 'Weber, Max', 'Polanyi, Karl', 'Braudel, Fernand', 'Kriedte, Peter', 'Aston, T. H.', 'Croot, Patricia', 'Mokyr, Joel', 'Landes, David', 'Hoyle, Richard', 'Overton, Mark', 'Bairoch, Paul', 'Kula, Witold', 'Skocpol, Theda', 'Moore, Barrington', 'Gramsci, Antonio', 'Lenin, V. I.', 'Wood, Ellen Meiksins', 'Banaji, Jairus', 'Bhaduri, Amit', 'Lazonick, William', 'Gordon, David', 'Shaikh, Anwar', 'Duménil, Gérard', 'Foley, Duncan', 'Piketty, Thomas', 'Arrighi, Giovanni', 'Amin, Samir'];
const TITLES = [
  ['Agrarian Class Structure and Economic Development in Pre-Industrial Europe', 1976, 'article'],
  ['The Origins of Capitalist Development: A Critique of Neo-Smithian Marxism', 1977, 'article'],
  ["Marx's First Model of the Transition to Capitalism", 1985, 'article'],
  ['The social basis of economic development', 1986, 'chapter'],
  ['Bourgeois Revolution and Transition to Capitalism', 1989, 'chapter'],
  ['Merchants and Revolution: Commercial Change, Political Conflict, and London\'s Overseas Traders', 2003, 'book'],
  ['Property and Progress: Where Adam Smith Went Wrong', 2007, 'chapter'],
  ['From theory to history: the European Dynamic', 2006, 'interview'],
] as const;

const locs = ['in_text', 'footnote', 'endnote', 'reference_list'];
const forms = ['explicit', 'parenthetical', 'not_named'];

const persons: UPerson[] = NAMES.map((name, i) => {
  const r = rng(i * 77 + 3);
  const big = i < 12 ? 1 : i < 30 ? 0.35 : 0.12;
  const events = Math.max(2, Math.round((r() ** 1.6) * 180 * big + 3 + (i === 0 ? 170 : 0)));
  const texts = Math.max(1, Math.min(8, Math.round(1 + r() * r() * 9 * (big > 0.3 ? 1.1 : 0.6) + (i < 4 ? 4 : 0))));
  const first = 1976 + Math.floor(r() * 31);
  const loc: Record<string, number> = {}; let left = events;
  locs.forEach((l, k) => { const v = k === 3 ? 0 : k === 2 ? left : Math.round(left * (0.2 + r() * 0.5)); if (v > 0) loc[l] = v; left -= v; });
  const fm: Record<string, number> = {}; left = events;
  forms.forEach((l, k) => { const v = k === 2 ? left : Math.round(left * (0.2 + r() * 0.5)); if (v > 0) fm[l] = v; left -= v; });
  return { id: i + 1, name, events, texts, first_year: first, last_year: Math.min(2025, first + Math.floor(r() * 20)), works_cited: Math.max(1, Math.round(texts / 2)), deepest: 'not_assessed' as const, locations: loc, forms: fm };
});

const works: WorkSummary[] = TITLES.map((t, i) => ({ id: i + 1, title: t[0], year: t[1], kind: t[2], filename: `brenner_${t[1]}.pdf`, pages: 18 + i * 9, events: 20 + i * 13, persons: 12 + i * 4 }));

function sum(key: 'locations' | 'forms') {
  const o: Record<string, number> = {};
  persons.forEach((p) => Object.entries(p[key]).forEach(([k, v]) => (o[k] = (o[k] || 0) + v)));
  return o;
}

function ledger(pid: number): Ledger {
  const p = persons.find((x) => x.id === pid) || persons[0];
  const r = rng(pid * 13);
  const sn = p.name.split(',')[0];
  const nTexts = Math.min(p.texts, works.length);
  let id = pid * 1000;
  const citing = works.slice(0, nTexts).map((w) => {
    const n = 1 + Math.floor(r() * 3);
    const events: LedgerEvent[] = Array.from({ length: n }, () => {
      const location = locs[Math.floor(r() * 3)] as LedgerEvent['location'];
      const conf = 0.45 + r() * 0.55;
      const page = 3 + Math.floor(r() * (w.pages - 3));
      return {
        id: ++id, page, printed_page: String(page + 2), location, form: forms[Math.floor(r() * 3)] as LedgerEvent['form'],
        marker: location === 'in_text' ? null : String(1 + Math.floor(r() * 60)),
        snippet: `In a consideration of the explanation of growth in the very long run, the work of ${p.name.split(', ').reverse().join(' ')} traditionally has been the place to start, and it is to this literature that the argument returns.`,
        note_text: location === 'in_text' ? null : `See ${p.name.split(', ').reverse().join(' ')}, Chapter ${1 + Math.floor(r() * 9)}, esp. pp. ${page}-${page + 6}; compare ${sn}'s earlier discussion.`,
        confidence: conf, method: r() > 0.3 ? 'rules' : 'rules+llm', cited_work_id: r() > 0.4 ? 1 : null, status: 'auto' as const,
      };
    });
    return { work_id: w.id, title: w.title, year: w.year, kind: w.kind, events };
  });
  const total = citing.reduce((a, c) => a + c.events.length, 0);
  return {
    thinker: { id: 1, name: 'Brenner, Robert' }, person: { id: p.id, name: p.name, variants: [sn, p.name.split(', ')[1] + ' ' + sn] },
    events: total, places: total, texts: citing.length, locations: p.locations, forms: p.forms,
    cited_works: [
      { id: 1, title: 'An Inquiry into the Nature and Causes of the Wealth of Nations', year: 1776, events: Math.ceil(total * 0.6), texts: Math.max(1, citing.length - 1), engagement: 'not_assessed' },
      { id: 2, title: 'The Wealth of Nations, Book I', year: 1776, events: Math.max(1, Math.floor(total * 0.2)), texts: 1, engagement: 'not_assessed' },
    ],
    unattributed_events: Math.floor(total * 0.2), citing_texts: citing,
  };
}

// ---- integrations mock state
const sv = (key: string, label: string, o: Partial<SettingView> = {}): SettingView => ({ key, label, secret: false, help: '', value: '', set: false, from_env: false, ...o });
const mockSources: SourceInfo[] = [
  { name: 'openalex', label: 'OpenAlex', description: 'Open catalogue of 250M+ works, authors and citation links. No key needed.', homepage: 'https://openalex.org', capabilities: ['search', 'doi', 'citations', 'references', 'authors', 'oa'], status: 'ready', local: false, needs_key: false,
    settings: [sv('OPENALEX_API_KEY', 'API key (optional)', { secret: true, help: 'Free at openalex.org; raises the daily budget.' })] },
  { name: 'crossref', label: 'Crossref', description: 'DOI registration agency: authoritative metadata for DOIs.', homepage: 'https://www.crossref.org', capabilities: ['search', 'doi', 'references'], status: 'ready', local: false, needs_key: false, settings: [] },
  { name: 'semantic_scholar', label: 'Semantic Scholar', description: 'Citation graph with influential-citation flags and citation contexts.', homepage: 'https://www.semanticscholar.org', capabilities: ['search', 'doi', 'citations', 'references'], status: 'needs_key', local: false, needs_key: true, settings: [] },
  { name: 'unpaywall', label: 'Unpaywall', description: 'Finds legal open-access copies of articles by DOI. Requires a contact email.', homepage: 'https://unpaywall.org', capabilities: ['oa'], status: 'ready', local: false, needs_key: false, settings: [] },
  { name: 'core', label: 'CORE', description: 'Aggregator of open-access research papers from repositories worldwide.', homepage: 'https://core.ac.uk', capabilities: ['search', 'oa'], status: 'disabled', local: false, needs_key: true,
    settings: [sv('CORE_API_KEY', 'API key', { secret: true, set: true, value: '••••a91f', from_env: true, help: 'Free at core.ac.uk/services/api.' })] },
  { name: 'internet_archive', label: 'Internet Archive', description: 'Full texts of out-of-copyright books and periodicals.', homepage: 'https://archive.org', capabilities: ['search', 'oa'], status: 'ready', local: false, needs_key: false, settings: [] },
  { name: 'grobid', label: 'GROBID', description: 'Parses PDF reference lists into structured citations.', homepage: 'https://github.com/kermitt2/grobid', capabilities: ['pdf_parse'], status: 'offline', local: true, needs_key: false,
    settings: [sv('GROBID_URL', 'Server URL', { value: 'http://localhost:8070', help: 'Where your GROBID service listens.' })] },
  { name: 'ollama', label: 'Ollama', description: 'Local language models for extraction, with no data leaving your machine.', homepage: 'https://ollama.com', capabilities: ['llm'], status: 'ready', local: true, needs_key: false,
    settings: [sv('OLLAMA_URL', 'Server URL', { value: 'http://localhost:11434' }), sv('OLLAMA_MODEL', 'Model', { value: 'llama3.1:8b' })] },
  { name: 'zotero', label: 'Zotero', description: 'Read your Zotero library and write confirmed citations back.', homepage: 'https://www.zotero.org', capabilities: ['library'], status: 'needs_key', local: false, needs_key: true,
    settings: [sv('ZOTERO_USER_ID', 'User ID'), sv('ZOTERO_API_KEY', 'API key', { secret: true })] },
];
mockSources[2].settings = [sv('SEMANTIC_SCHOLAR_API_KEY', 'API key', { secret: true, help: 'Free from semanticscholar.org/product/api.' })];
const mockGlobal: SettingView[] = [
  sv('CANON_CONTACT_EMAIL', 'Contact email for polite API pools', { help: 'OpenAlex, Crossref and Unpaywall ask callers to identify themselves. Used only in request headers.', value: 'reader@example.org', set: true }),
  sv('CANON_OFFLINE', 'Offline mode', { help: 'Set to 1 to stop all network calls. Cached results still work.' }),
  sv('CANON_CACHE_DAYS', 'Cache lifetime in days', { value: '14' }),
];
function mockState(): IntegrationsState {
  return { offline: false, contact_email_set: true, settings: mockGlobal, sources: mockSources };
}
const W = (o: Partial<ExtWork> & { title: string }): ExtWork => ({ source: 'openalex', id: null, doi: null, authors: [], year: null, venue: null, kind: 'article', abstract: null, url: null, cited_by_count: null, oa_url: null, ids: {}, extra: {}, ...o });
const mockWorks: ExtWork[] = [
  W({ title: 'Agrarian Class Structure and Economic Development in Pre-Industrial Europe', id: 'W2084331', doi: '10.1093/past/70.1.30', authors: ['Brenner, Robert'], year: 1976, venue: 'Past & Present', cited_by_count: 3120, oa_url: 'https://example.org/brenner1976.pdf', ids: { openalex: 'W2084331', doi: '10.1093/past/70.1.30' }, extra: { sources: ['openalex', 'crossref'] } }),
  W({ title: 'The Origins of Capitalist Development: A Critique of Neo-Smithian Marxism', id: 'W1990221', doi: '10.1111/nlr.1977.104', authors: ['Brenner, Robert'], year: 1977, venue: 'New Left Review', cited_by_count: 2480, ids: { openalex: 'W1990221', semantic_scholar: 'a3f19c0e' }, extra: { sources: ['openalex', 'semantic_scholar'] } }),
  W({ title: 'Merchants and Revolution: Commercial Change, Political Conflict, and London\'s Overseas Traders, 1550-1653', source: 'crossref', doi: '10.1017/cbo9780511560460', authors: ['Brenner, Robert'], year: 1993, venue: 'Cambridge University Press', kind: 'book', cited_by_count: 910, ids: { doi: '10.1017/cbo9780511560460' }, extra: { sources: ['crossref'] } }),
];
const mockCites: ExtWork[] = [
  W({ title: 'The Brenner Debate Revisited', id: 'W3301', authors: ['Aston, T. H.', 'Philpin, C. H. E.'], year: 1985, venue: 'Cambridge University Press', kind: 'book', cited_by_count: 1850, ids: { openalex: 'W3301' }, extra: { is_influential: true, contexts: ['…following Brenner\'s account of class structure, the argument turns on the lords\' ability to extract surplus…'] } }),
  W({ title: 'Capitalism and Agrarian Change in Early Modern England', id: 'W3302', authors: ['Wood, Ellen Meiksins'], year: 1999, venue: 'Verso', kind: 'book', cited_by_count: 640, ids: { openalex: 'W3302' }, extra: { is_influential: false } }),
];
const mockAuthors: ExtAuthor[] = [
  { name: 'Robert Brenner', source: 'openalex', id: 'A5012', orcid: '0000-0002-1825-0097', affiliation: 'University of California, Los Angeles', works_count: 64, cited_by_count: 12800, years: null, url: 'https://openalex.org/A5012', ids: { openalex: 'A5012' } },
  { name: 'R. Brenner', source: 'openalex', id: 'A9977', orcid: null, affiliation: null, works_count: 3, cited_by_count: 14, years: null, url: null, ids: { openalex: 'A9977' } },
];
function mockDiscover(term: string) {
  const doi = /10\.\d{4,9}\/\S+/.exec(term)?.[0];
  if (doi) return { doi, verified: true, work: mockWorks[0], results: [{ ...mockWorks[0], doi }], found_in: ['crossref', 'openalex'], errors: { semantic_scholar: 'needs an API key' }, sources: ['openalex', 'crossref'], oa: [{ url: 'https://example.org/brenner1976.pdf', source: 'unpaywall', kind: 'pdf', version: 'publishedVersion', license: 'cc-by', host: 'Example Repository' }] };
  return { q: term, results: mockWorks, errors: { semantic_scholar: 'needs an API key (set SEMANTIC_SCHOLAR_API_KEY)', core: 'disabled' }, sources: ['openalex', 'crossref'] };
}
const mockLinks: Record<string, { source: string; value: string; url: string | null; data: Record<string, unknown> | null }[]> = {};

const pageText = (w: number, n: number) => `[Mock text of work ${w}, page ${n}]\n\nThe argument of this section turns on the relation between lords and peasants. Smith's framework, as Brenner reads it, treats exchange as the engine of development, while the evidence from English agrarian history points elsewhere.¹\n\n¹ See Smith, Wealth of Nations, Book III.`;

export async function mockHandle(method: string, path: string, body?: unknown, _form?: FormData): Promise<unknown> {
  const [route, qs] = path.split('?');
  const q = new URLSearchParams(qs || '');
  const seg = route.split('/').filter(Boolean);
  if (route === '/meta') return delay({ demo: false });
  if (route === '/health') return delay({ ok: true, db: 'sqlite', llm: { provider: 'anthropic', model: 'mock-model' } });
  if (route.startsWith('/ingest/')) return delay({ thinkers: 1, works_added: works.length, works_skipped: 0, events: 412, errors: [] });
  if (route === '/thinkers') return delay([{ id: 1, name: 'Brenner, Robert', works: works.length, events: 412, persons: persons.length, year_from: 1976, year_to: 2007 }, { id: 2, name: 'Wood, Ellen Meiksins', works: 4, events: 96, persons: 31, year_from: 1981, year_to: 2012 }]);
  if (seg[0] === 'thinkers' && seg.length === 2)
    return delay({ id: 1, name: 'Brenner, Robert', works: works.length, pages: 410, events: 412, persons: persons.length, references: 23, unresolved: 4, low_confidence: 7, year_from: 1976, year_to: 2007, kinds: { article: 2, chapter: 3, book: 1, interview: 1, thesis: 0, magazine: 1 }, locations: sum('locations'), forms: sum('forms'), last_extraction: { at: new Date().toISOString(), method: 'rules', cost_usd: 0 } });
  if (seg[0] === 'thinkers' && seg[2] === 'works') return delay(works);
  if (seg[0] === 'thinkers' && seg[2] === 'universe') {
    let ps = persons.filter((p) => p.events >= Number(q.get('min_events') || 1));
    if (q.get('year_from')) ps = ps.filter((p) => (p.first_year || 0) >= Number(q.get('year_from')));
    if (q.get('year_to')) ps = ps.filter((p) => (p.first_year || 0) <= Number(q.get('year_to')));
    ps = [...ps].sort((a, b) => (q.get('rank') === 'texts' ? b.texts - a.texts : b.events - a.events)).slice(0, Number(q.get('top') || 60));
    return delay({ thinker: { id: 1, name: 'Brenner, Robert', texts: works.length }, totals: { persons: persons.length, events: 412, shown: ps.length }, persons: ps });
  }
  if (seg[0] === 'thinkers' && seg[2] === 'ledger') return delay(ledger(Number(seg[3])));
  if (seg[0] === 'thinkers' && seg[2] === 'extract') return delay({ events: 412, llm_calls: (body as { use_llm?: boolean })?.use_llm ? 9 : 0, cost_usd: (body as { use_llm?: boolean })?.use_llm ? 0.04 : 0, method: 'rules' });
  if (seg[0] === 'works' && seg.length === 2) { const w = works[Number(seg[1]) - 1] || works[0]; return delay({ ...w, thinker_id: 1, thinker: 'Brenner, Robert' }); }
  if (seg[0] === 'works' && seg[2] === 'pages') return delay({ work_id: Number(seg[1]), page: Number(seg[3]), printed_page: String(Number(seg[3]) + 2), text: pageText(Number(seg[1]), Number(seg[3])) });
  if (seg[0] === 'events' && method === 'PATCH') return delay({ ...(ledger(1).citing_texts[0].events[0]), id: Number(seg[1]), ...(body as object) });
  if (route === '/search') {
    const term = q.get('q') || '';
    return delay({ q: term, total: 3, results: works.slice(0, 3).map((w, i) => ({ work_id: w.id, title: w.title, year: w.year, kind: w.kind, thinker_id: 1, thinker: 'Brenner, Robert', page: 4 + i * 7, printed_page: String(6 + i * 7), snippet: `…the transition to capitalism depends on <mark>${term.replace(/[<>&]/g, '')}</mark> relations &amp; class structure in the countryside…` })) });
  }
  if (route === '/integrations' && method === 'GET') return delay(mockState());
  if (route === '/integrations/settings') {
    const vals = (body as { values: Record<string, string | null> }).values;
    for (const [k, v] of Object.entries(vals)) {
      const en = /^CANON_(.+)_ENABLED$/.exec(k);
      if (en) { const s = mockSources.find((x) => x.name.toUpperCase() === en[1]); if (s) s.status = v === '0' ? 'disabled' : s.needs_key && !s.settings.some((x) => x.set) ? 'needs_key' : 'ready'; continue; }
      for (const st of [...mockGlobal, ...mockSources.flatMap((x) => x.settings)]) if (st.key === k) { st.set = !!v; st.value = st.secret ? (v ? '••••' + v.slice(-4) : '') : v || ''; }
    }
    return delay(mockState());
  }
  if (route === '/integrations/cache') return delay({ deleted: 128 });
  if (seg[0] === 'integrations' && seg[2] === 'test') { const s = mockSources.find((x) => x.name === seg[1]); return delay(s && s.status === 'ready' ? { ok: true, status: 'ready', detail: '10 result(s) for a test search' } : { ok: false, status: s?.status || 'unknown' }); }
  if (route === '/discover/search') return delay(mockDiscover(q.get('q') || ''));
  if (route === '/discover/oa') return delay({ links: [{ url: 'https://example.org/paper.pdf', source: 'unpaywall', kind: 'pdf', version: 'publishedVersion', license: 'cc-by', host: 'Example Repository' }, { url: 'https://archive.org/details/example', source: 'internet_archive', kind: 'landing', version: null, license: null, host: 'Internet Archive' }], errors: {} });
  if (route === '/harvest') { const b = body as { thinker: string }; return delay({ thinkers: 1, works_added: 1, works_skipped: 0, events: 37, errors: [], work_id: 3, thinker_id: b.thinker.startsWith('Wood') ? 2 : 1, url: 'https://example.org/paper.pdf', errors_by_url: {} }); }
  if (seg[0] === 'discover' && seg[2] === 'works') return delay({ source: seg[1], id: seg[3], direction: seg[seg.length - 1], results: mockCites });
  if (route === '/discover/authors') return delay({ q: '', results: mockAuthors, errors: {} });
  if (seg[0] === 'cited-works' && seg[2] === 'candidates') return delay({ q: '', results: mockWorks.map((w, i) => ({ ...w, match_score: [0.92, 0.41, 0.2][i] })), errors: { semantic_scholar: 'needs an API key' } });
  if (seg[0] === 'persons' && seg[2] === 'candidates') return delay({ q: '', results: mockAuthors, errors: {} });
  if (seg[0] === 'links') {
    const k = seg[1] + '/' + seg[2];
    if (method === 'PUT') { const b = body as { source: string; value: string; url?: string | null; data?: Record<string, unknown> }; mockLinks[k] = [...(mockLinks[k] || []).filter((l) => l.source !== b.source), { source: b.source, value: b.value, url: b.url ?? null, data: b.data ?? null }]; }
    return delay(mockLinks[k] || []);
  }
  throw new Error('mock: unhandled ' + method + ' ' + path);
}
