import { useEffect, useState } from 'react';
import { api } from './api';
import type { SearchResponse, ThinkerSummary } from './types';
import { KINDS } from './types';
import { ErrorNote, ReaderTarget } from './common';

export default function SearchView({ initialQ, openReader }: { initialQ: string; openReader: (t: ReaderTarget) => void }) {
  const [q, setQ] = useState(initialQ);
  const [thinker, setThinker] = useState('');
  const [kind, setKind] = useState('');
  const [thinkers, setThinkers] = useState<ThinkerSummary[]>([]);
  const [res, setRes] = useState<SearchResponse | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [active, setActive] = useState(initialQ);

  useEffect(() => { api.thinkers().then(setThinkers).catch(() => {}); }, []);
  useEffect(() => { setQ(initialQ); setActive(initialQ); }, [initialQ]);
  useEffect(() => {
    if (!active.trim()) { setRes(null); return; }
    setErr(null);
    api.search(active, thinker ? Number(thinker) : undefined, kind || undefined).then(setRes).catch(setErr);
  }, [active, thinker, kind]);

  return (
    <div className="page">
      <div className="eyebrow">Search</div>
      <h1>Search the texts</h1>
      <form className="filters" onSubmit={(e) => { e.preventDefault(); setActive(q); }}>
        <input className="big" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder='Words, "exact phrases", OR, -exclusion' />
        <select value={thinker} onChange={(e) => setThinker(e.target.value)}>
          <option value="">All thinkers</option>
          {thinkers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">All kinds</option>
          {KINDS.map((k) => <option key={k}>{k}</option>)}
        </select>
        <button className="btn primary">Search</button>
      </form>
      <ErrorNote e={err} />
      {res && <p className="muted">{res.total} result{res.total === 1 ? '' : 's'}{res.results.length < res.total ? ` (showing ${res.results.length})` : ''}</p>}
      <div className="results">
        {res?.results.map((r, i) => (
          <button key={i} className="result" onClick={() => openReader({ workId: r.work_id, page: r.page })}>
            <div className="result-head">
              <b>{r.title}</b> <span className="muted">{r.year ?? ''}</span>
              <span className="muted"> · {r.thinker} · {r.kind}</span>
              <span className="pg">p. {r.printed_page ?? r.page}</span>
            </div>
            {/* The server HTML-escapes everything except the <mark> highlight tags, so this is the only place raw HTML is rendered. */}
            <div className="snippet" dangerouslySetInnerHTML={{ __html: r.snippet }} />
          </button>
        ))}
      </div>
      {res && res.total === 0 && <p className="muted">Nothing found.</p>}
    </div>
  );
}
