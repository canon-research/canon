import { useEffect, useState } from 'react';
import { api } from './api';
import type { DiscoverResponse, ExtWork, HarvestReport, OALink, ThinkerSummary } from './types';
import { surname } from './types';
import { ErrorNote } from './common';

const GRAPH_SOURCES = ['openalex', 'semantic_scholar'];

export function graphRef(w: ExtWork): { source: string; id: string } | null {
  for (const s of GRAPH_SOURCES) if (w.ids?.[s]) return { source: s, id: w.ids[s] };
  if (w.id && GRAPH_SOURCES.includes(w.source)) return { source: w.source, id: w.id };
  return null;
}

export function authorsLabel(a: string[]): string {
  if (!a.length) return '';
  const names = a.slice(0, 4).map(surname);
  return names.join(', ') + (a.length > 4 ? ` +${a.length - 4}` : '');
}

export function SourceErrors({ errors }: { errors?: Record<string, string> }) {
  const e = Object.entries(errors || {});
  if (!e.length) return null;
  return <p className="muted small src-errors">{e.map(([k, v]) => `${k}: ${v.startsWith(k + ':') ? v.slice(k.length + 1).trim() : v}`).join(' · ')}</p>;
}

export function OaLinks({ links, errors }: { links: OALink[]; errors?: Record<string, string> }) {
  return (
    <div className="oa-list">
      {links.length === 0 && <div className="muted small">No open-access copy found.</div>}
      {links.map((l, i) => (
        <div key={i} className="oa-row">
          <a className="link" href={l.url} target="_blank" rel="noreferrer">{l.host || new URL(l.url, 'http://x').hostname}</a>
          <span className="tag">{l.kind}</span>
          {l.version && <span className="tag">{l.version.replace('Version', '')}</span>}
          {l.license && <span className="tag">{l.license}</span>}
          <span className="muted small">via {l.source}</span>
        </div>
      ))}
      <SourceErrors errors={errors} />
    </div>
  );
}

function Compact({ w }: { w: ExtWork }) {
  return (
    <div className="cmp">
      <div><span className="cmp-title">{w.title}</span> <span className="muted">{[authorsLabel(w.authors), w.year].filter(Boolean).join(' · ')}</span>
        {w.extra?.is_influential && <span className="pill green" title="Marked influential by Semantic Scholar">influential</span>}
        {w.cited_by_count != null && <span className="muted small"> · cited {w.cited_by_count.toLocaleString()}</span>}</div>
      {(w.extra?.contexts as string[] | undefined)?.slice(0, 2).map((c, i) => <blockquote key={i} className="small">{c}</blockquote>)}
    </div>
  );
}

function GraphList({ w, dir }: { w: ExtWork; dir: 'citations' | 'references' }) {
  const ref = graphRef(w)!;
  const [data, setData] = useState<ExtWork[] | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api.discoverGraph(ref.source, ref.id, dir).then((r) => setData(r.results)).catch(setErr); }, [ref.source, ref.id, dir]);
  return (
    <div className="sub">
      <ErrorNote e={err} />
      {!data && !err && <span className="muted small">Loading…</span>}
      {data && data.length === 0 && <span className="muted small">None found.</span>}
      {data?.map((x, i) => <Compact key={i} w={x} />)}
    </div>
  );
}

function AddToCorpus({ w, thinkers }: { w: ExtWork; thinkers: ThinkerSummary[] }) {
  const [pick, setPick] = useState(thinkers[0]?.name ?? '__new');
  const [fresh, setFresh] = useState('');
  const [busy, setBusy] = useState(false);
  const [rep, setRep] = useState<HarvestReport | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const target = pick === '__new' ? fresh.trim() : pick;
  const go = async () => {
    setBusy(true); setErr(null); setRep(null);
    try {
      setRep(await api.harvest({ thinker: target, doi: w.doi, title: w.title, year: w.year, ...(!w.doi && w.oa_url ? { url: w.oa_url } : {}) }));
    } catch (e) { setErr(e); }
    setBusy(false);
  };
  return (
    <div className="sub">
      <div className="row-inline">
        <span className="muted small">Add the open-access text to</span>
        <select value={pick} onChange={(e) => setPick(e.target.value)}>
          {thinkers.map((t) => <option key={t.id} value={t.name}>{t.name}</option>)}
          <option value="__new">New thinker…</option>
        </select>
        {pick === '__new' && <input value={fresh} onChange={(e) => setFresh(e.target.value)} placeholder="Surname, Given" />}
        <button className="btn sm primary" disabled={busy || !target} onClick={go}>{busy ? 'Downloading…' : 'Add'}</button>
      </div>
      <ErrorNote e={err} />
      {rep && (
        <div className="panel ok slim">
          {rep.works_added ? `Added to the corpus: ${rep.events} citation events extracted.` : 'Already in the corpus (skipped).'}{' '}
          <a className="link" href={`#/thinker/${rep.thinker_id}/universe`}>Open thinker</a>
          {rep.errors?.length > 0 && <ul>{rep.errors.map((x, i) => <li key={i} className="red-t">{x}</li>)}</ul>}
        </div>
      )}
    </div>
  );
}

function Result({ w, thinkers }: { w: ExtWork; thinkers: ThinkerSummary[] }) {
  const [panel, setPanel] = useState<'' | 'oa' | 'add' | 'citations' | 'references'>('');
  const [oa, setOa] = useState<{ links: OALink[]; errors: Record<string, string> } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const ref = graphRef(w);
  const sources = (w.extra?.sources as string[] | undefined) ?? [w.source];
  const toggle = (p: typeof panel) => setPanel((cur) => (cur === p ? '' : p));

  const findOA = async () => {
    toggle('oa');
    if (oa) return;
    setErr(null);
    try { setOa(await api.findOA({ doi: w.doi, title: w.title, year: w.year, authors: w.authors })); } catch (e) { setErr(e); }
  };

  return (
    <article className="work">
      <div className="work-head">
        <h3>{w.url ? <a href={w.url} target="_blank" rel="noreferrer">{w.title}</a> : w.title}</h3>
        {w.oa_url && <a className="pill green" href={w.oa_url} target="_blank" rel="noreferrer" title="Open-access copy known">Open access</a>}
      </div>
      <div className="meta">
        {[authorsLabel(w.authors), w.year, w.venue].filter(Boolean).join(' · ')}
      </div>
      <div className="chiprow tight">
        {w.kind && <span className="tag">{w.kind}</span>}
        {w.cited_by_count != null && <span className="tag">cited by {w.cited_by_count.toLocaleString()}</span>}
        {w.doi && <a className="tag doi" href={`https://doi.org/${w.doi}`} target="_blank" rel="noreferrer">DOI {w.doi}</a>}
        <span className="muted small">found in {sources.join(', ')}</span>
      </div>
      <div className="actions">
        <button className={'btn sm' + (panel === 'oa' ? ' active' : '')} onClick={findOA}>Find open-access copy</button>
        <button className={'btn sm' + (panel === 'add' ? ' active' : '')} onClick={() => toggle('add')}>Add to corpus</button>
        {ref && <>
          <button className={'btn sm' + (panel === 'citations' ? ' active' : '')} onClick={() => toggle('citations')}>Cited by</button>
          <button className={'btn sm' + (panel === 'references' ? ' active' : '')} onClick={() => toggle('references')}>References</button>
        </>}
      </div>
      {panel === 'oa' && <div className="sub"><ErrorNote e={err} />{!oa && !err && <span className="muted small">Looking…</span>}{oa && <OaLinks links={oa.links} errors={oa.errors} />}</div>}
      {panel === 'add' && <AddToCorpus w={w} thinkers={thinkers} />}
      {panel === 'citations' && ref && <GraphList w={w} dir="citations" />}
      {panel === 'references' && ref && <GraphList w={w} dir="references" />}
    </article>
  );
}

export default function Discover({ initialQ }: { initialQ: string }) {
  const [q, setQ] = useState(initialQ);
  const [res, setRes] = useState<DiscoverResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [thinkers, setThinkers] = useState<ThinkerSummary[]>([]);
  useEffect(() => { api.thinkers().then(setThinkers).catch(() => undefined); }, []);

  const run = async (term: string) => {
    if (!term.trim()) return;
    setBusy(true); setErr(null);
    try { setRes(await api.discover(term.trim())); } catch (e) { setErr(e); setRes(null); }
    setBusy(false);
  };
  useEffect(() => { if (initialQ) run(initialQ); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);

  return (
    <div className="page">
      <div className="eyebrow">Discover</div>
      <h1>Find works outside the corpus</h1>
      <p className="statsline">Search the open catalogues you have enabled, by title, topic or DOI. <a className="link" href="#/integrations">Choose sources</a></p>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); run(q); }}>
        <input className="big" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title, author, topic, or a DOI (10.1093/…)" autoFocus />
        <button className="btn primary" disabled={busy || !q.trim()}>{busy ? 'Searching…' : 'Search'}</button>
      </form>
      <ErrorNote e={err} />
      {res && (
        <>
          {res.verified !== undefined && res.results.length > 0 && (
            <p className="small">{res.verified ? <span className="pill green">DOI verified</span> : <span className="pill amber">DOI not verified by Crossref or DataCite</span>}
              {res.found_in && res.found_in.length > 0 && <span className="muted"> found in {res.found_in.join(', ')}</span>}</p>
          )}
          {res.oa && res.oa.length > 0 && <div className="panel slim"><div className="eyebrow">Open-access copies</div><OaLinks links={res.oa} /></div>}
          <p className="muted small">{res.results.length} result{res.results.length === 1 ? '' : 's'}{res.sources?.length ? ` from ${res.sources.join(', ')}` : ''}</p>
          <div className="works">{res.results.map((w, i) => <Result key={(w.doi || w.id || w.title) + i} w={w} thinkers={thinkers} />)}</div>
          {res.results.length === 0 && <div className="panel empty"><p className="muted">{Object.keys(res.errors || {}).length ? 'Nothing found, and some sources could not be reached (see below).' : 'Nothing found. Try fewer words, or enable more sources.'}</p></div>}
          <SourceErrors errors={res.errors} />
        </>
      )}
    </div>
  );
}
