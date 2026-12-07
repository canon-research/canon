import { useEffect, useMemo, useState } from 'react';
import type { PageProps } from '../registry';
import type { ReaderTarget } from '../../common';
import { ErrorNote, useDemo, yearsLabel } from '../../common';
import { KINDS } from '../../types';
import { Empty, useLoad } from '../ui';
import { colorOf, notInDemo, semApi } from './api';
import MapChart from './MapChart';
import { Highlighted, IndexBar, ModelNote } from './parts';
import type { Clusters, Concepts, Hit, Preset, SearchRes, Voices } from './types';
import { useThinkers } from './useThinkers';
import './semantic.css';

type Tab = 'search' | 'clusters' | 'voices' | 'concepts';
const TABS: [Tab, string][] = [['search', 'Search'], ['clusters', 'Clusters'], ['voices', 'Voices'], ['concepts', 'Top concepts']];

export default function ConceptsPage({ query, openReader }: PageProps) {
  const [tab, setTab] = useState<Tab>('search');
  const [version, setVersion] = useState(0);
  const status = useLoad(() => semApi.status(), [version]);
  const [pending, setPending] = useState<{ q?: string; preset?: string } | null>(
    query.get('preset') ? { preset: query.get('preset')! } : query.get('q') ? { q: query.get('q')! } : null);
  const runSearch = (s: { q?: string; preset?: string }) => { setPending(s); setTab('search'); };
  return (
    <div className="page wide">
      <div className="eyebrow">Concepts & semantic search</div>
      <h1>Concepts</h1>
      <p className="muted">Find passages by what they are about, not just the words they use; see how works and thinkers group; and read each thinker's key terms.</p>
      <IndexBar status={status.data} onBuilt={() => setVersion((v) => v + 1)} />
      <div className="tabs">
        {TABS.map(([k, l]) => <a key={k} className={tab === k ? 'active' : ''} href="#" onClick={(e) => { e.preventDefault(); setTab(k); }}>{l}</a>)}
      </div>
      {tab === 'search' && <SearchTab key={version} openReader={openReader} pending={pending} clear={() => setPending(null)} />}
      {tab === 'clusters' && <ClustersTab key={version} openReader={openReader} onTerm={(t) => runSearch({ q: t })} />}
      {tab === 'voices' && <VoicesTab key={version} />}
      {tab === 'concepts' && <ConceptsTab key={version} onPick={runSearch} />}
    </div>
  );
}

// ---------------------------------------------------------------- search

export function HitCard({ hit, openReader, similar = true }: { hit: Hit; openReader: (t: ReaderTarget) => void; similar?: boolean }) {
  const [more, setMore] = useState<Hit[] | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = () => semApi.similar(hit.passage_id).then((r) => setMore(r.results)).catch(setErr);
  return (
    <div className="sem-hit">
      <div className="sem-hit-head">
        <b>{hit.work}</b><span className="muted">{hit.year ?? ''} · {hit.thinker} · {hit.kind}</span>
        <span className="tag">p. {hit.printed_page ?? hit.page}</span>
        <span className="score" title="Cosine similarity between the passage and the query">similarity {hit.score.toFixed(2)}</span>
      </div>
      <p><Highlighted text={hit.text} hl={hit.highlight} /></p>
      <div className="sem-hit-actions">
        <button className="btn sm" onClick={() => openReader({ workId: hit.work_id, page: hit.page })}>Open in reader</button>
        {similar && <button className="btn sm" onClick={() => (more ? setMore(null) : load())}>{more ? 'Hide similar' : 'More like this'}</button>}
      </div>
      <ErrorNote e={err && (notInDemo(err) ? new Error('"More like this" for this passage is available when you install Canon.') : err)} />
      {more && <div className="sem-sim">{more.length === 0 ? <span className="muted">No similar passages.</span> : more.map((m) => <HitCard key={m.passage_id} hit={m} openReader={openReader} similar={false} />)}</div>}
    </div>
  );
}

function SearchTab({ openReader, pending, clear }: { openReader: (t: ReaderTarget) => void; pending: { q?: string; preset?: string } | null; clear: () => void }) {
  const demo = useDemo();
  const thinkers = useThinkers();
  const presets = useLoad(() => semApi.presets(), []);
  const [q, setQ] = useState(pending?.q || '');
  const [preset, setPreset] = useState<Preset | null>(null);
  const [slug, setSlug] = useState(pending?.preset || '');
  const [anchor, setAnchor] = useState('');
  const [weight, setWeight] = useState(0.35);
  const [picked, setPicked] = useState<number[]>([]);
  const [yf, setYf] = useState('');
  const [yt, setYt] = useState('');
  const [kinds, setKinds] = useState<string[]>([]);
  const [res, setRes] = useState<SearchRes | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const toggle = <T,>(xs: T[], x: T) => (xs.includes(x) ? xs.filter((y) => y !== x) : [...xs, x]);

  const run = (p: Parameters<typeof semApi.search>[0]) => {
    setBusy(true); setErr(null);
    semApi.search(p).then(setRes).catch((e) => { setErr(e); setRes(null); }).finally(() => setBusy(false));
  };
  const go = () => {
    if (!q.trim() && !anchor) return;
    setSlug('');
    run({ q, anchor: anchor ? Number(anchor) : undefined, weight, thinkers: picked, yearFrom: yf, yearTo: yt, kinds });
  };
  const usePreset = (p: Preset) => {
    setPreset(p); setSlug(p.slug); setQ(p.q); setAnchor(p.anchor ? String(p.anchor) : ''); setWeight(p.weight || 0.35);
    run({ preset: p.slug });
  };
  useEffect(() => {
    if (pending?.preset) { setSlug(pending.preset); run({ preset: pending.preset }); clear(); }
    else if (pending?.q) { setQ(pending.q); run({ q: pending.q }); clear(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending]);
  // a clicked concept resolves to its term for the box
  useEffect(() => { if (res && slug && !q) setQ(res.query); }, [res, slug, q]);
  void preset;

  return (
    <div>
      <form className="sem-form" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <input className="big" value={q} onChange={(e) => { setQ(e.target.value); setSlug(''); }}
          placeholder='Describe an idea: "market dependence of households", "the state as creditor"…' />
        <select value={anchor} onChange={(e) => setAnchor(e.target.value)} title="Blend the query with one thinker's overall voice">
          <option value="">No anchor thinker</option>
          {thinkers.map((t) => <option key={t.id} value={t.id}>…the way {t.name} does</option>)}
        </select>
        <button className="btn primary" disabled={busy}>{busy ? 'Searching…' : 'Search'}</button>
      </form>
      {anchor && (
        <div className="sem-filters">
          <label>Anchor weight <input type="range" min={0} max={1} step={0.05} value={weight} onChange={(e) => setWeight(Number(e.target.value))} /> {Math.round(weight * 100)}% voice, {Math.round((1 - weight) * 100)}% query</label>
          <span>The anchor's own passages are left out so you see other texts that read like them.</span>
        </div>
      )}
      <div className="sem-filters">
        <span>Thinkers:</span>
        {thinkers.map((t) => <button type="button" key={t.id} className={'chip' + (picked.includes(t.id) ? ' on' : '')} onClick={() => setPicked(toggle(picked, t.id))}>{t.name}</button>)}
        <label>from <input type="number" value={yf} onChange={(e) => setYf(e.target.value)} placeholder="year" /></label>
        <label>to <input type="number" value={yt} onChange={(e) => setYt(e.target.value)} placeholder="year" /></label>
        <span>Kind:</span>
        {KINDS.slice(0, 6).map((k) => <button type="button" key={k} className={'chip' + (kinds.includes(k) ? ' on' : '')} onClick={() => setKinds(toggle(kinds, k))}>{k}</button>)}
      </div>
      <div className="chiprow">
        <span className="muted">Try:</span>
        {presets.data?.presets.map((p) => (
          <button key={p.slug} className="chip" onClick={() => usePreset(p)} title={p.anchor_name ? `anchored on ${p.anchor_name}` : undefined}>
            {p.q}{p.anchor_name ? ` (the way ${p.anchor_name.split(',')[0]} does)` : ''}
          </button>
        ))}
      </div>
      {err != null && (demo && notInDemo(err)
        ? <div className="panel">Free-text search is available when you install Canon. In this read-only demo, try one of the suggested searches or click a concept.</div>
        : <ErrorNote e={err} />)}
      {res && (
        <p className="muted">
          {res.results.length} of {res.candidates} passages{res.anchor ? <> · anchored on <b>{res.anchor.name}</b> at {Math.round(res.anchor.weight * 100)}%</> : null}
          {res.indexed_now ? ' · the index was updated for this search' : ''} · <ModelNote info={res.model} />
        </p>
      )}
      {res?.results.map((h) => <HitCard key={h.passage_id} hit={h} openReader={openReader} />)}
      {res && res.results.length === 0 && <Empty title="No passages match">Loosen the filters, or run Refresh index if you added texts recently.</Empty>}
    </div>
  );
}

// ---------------------------------------------------------------- clusters

function ClustersTab({ openReader, onTerm }: { openReader: (t: ReaderTarget) => void; onTerm: (t: string) => void }) {
  const demo = useDemo();
  const [level, setLevel] = useState<'works' | 'passages'>('works');
  const [k, setK] = useState('');
  const [colorBy, setColorBy] = useState<'cluster' | 'thinker'>('thinker');
  const [active, setActive] = useState<number | null>(null);
  const { data, err, loading } = useLoad(() => semApi.clusters(level, k ? Number(k) : undefined), [level, k]);
  const idx = useMemo(() => Object.fromEntries((data?.thinkers || []).map((t, i) => [t.id, i])), [data]);
  return (
    <div>
      <div className="sem-filters">
        <span>Group</span>
        <button className={'chip' + (level === 'works' ? ' on' : '')} onClick={() => { setLevel('works'); setActive(null); }}>works</button>
        <button className={'chip' + (level === 'passages' ? ' on' : '')} onClick={() => { setLevel('passages'); setActive(null); }}>passages</button>
        <label>number of clusters <input type="number" min={2} max={30} value={k} disabled={demo} placeholder={data?.default_k ? `auto ${data.default_k}` : 'auto'} onChange={(e) => { setK(e.target.value); setActive(null); }} /></label>
        <span>Colour by</span>
        <button className={'chip' + (colorBy === 'thinker' ? ' on' : '')} onClick={() => setColorBy('thinker')}>thinker</button>
        <button className={'chip' + (colorBy === 'cluster' ? ' on' : '')} onClick={() => setColorBy('cluster')}>cluster</button>
      </div>
      <ErrorNote e={err} />
      {loading && !data && <p className="muted">Clustering…</p>}
      {data && data.clusters.length === 0 && <Empty title="Not enough indexed text to cluster">Add texts and build the index.</Empty>}
      {data && data.clusters.length > 0 && (
        <div className="sem-grid">
          <div>
            <MapChart points={data.points} colorBy={colorBy} thinkerIndex={idx} active={active} onPick={(c) => setActive(active === c ? null : c)} />
            <div className="chiprow">
              {colorBy === 'thinker'
                ? data.thinkers.map((t, i) => <span key={t.id} className="muted small"><span className="sem-dot" style={{ background: colorOf(i) }} />{t.name}</span>)
                : data.clusters.map((c) => <span key={c.id} className="muted small"><span className="sem-dot" style={{ background: colorOf(c.id) }} />{c.label}</span>)}
            </div>
            <p className="muted small">Each dot is one {level === 'works' ? 'work' : 'passage'}; closer dots read more alike. Axes are the two directions of greatest variation, so distances are approximate.{data.sampled ? ` Showing ${data.sampled.shown} of ${data.sampled.of} passages.` : ''}</p>
          </div>
          <div>
            {data.clusters.map((c) => (
              <div key={c.id} className={'sem-cluster' + (active === c.id ? ' on' : '')} onClick={() => setActive(active === c.id ? null : c.id)}>
                <h4><span className="sem-dot" style={{ background: colorOf(c.id) }} />{c.label} <span className="muted">· {c.size} {level}</span>
                  {c.cross_thinker && <span className="tag" style={{ marginLeft: 8 }} title="Members come from more than one thinker">across thinkers</span>}</h4>
                <div className="sem-stack">{c.composition.map((p) => <i key={p.thinker_id} title={`${p.name}: ${p.n}`} style={{ width: `${(100 * p.n) / c.size}%`, background: colorOf(idx[p.thinker_id] ?? 0) }} />)}</div>
                <div className="muted small">{c.composition.map((p) => `${p.name.split(',')[0]} ${p.n}`).join(' · ')} · cohesion {c.cohesion.toFixed(2)}</div>
                <div className="sem-terms">{c.terms.map((t) => <button key={t} className="chip" onClick={(e) => { e.stopPropagation(); onTerm(t); }} title="Search for passages about this">{t}</button>)}</div>
                {active === c.id && (
                  <ul className="sem-members">
                    {c.members.map((m) => (
                      <li key={m.id}>
                        <a onClick={(e) => { e.stopPropagation(); openReader({ workId: m.work_id ?? m.id, page: m.page ?? 1 }); }}>
                          {m.title}{m.page ? `, p. ${m.printed_page ?? m.page}` : ''}
                        </a> <span className="muted">{yearsLabel(m.year, m.year)} · {m.thinker}</span>
                        {m.snippet && <div className="muted">{m.snippet}…</div>}
                      </li>
                    ))}
                    {c.more > 0 && <li className="muted">and {c.more} more</li>}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- voices

function heat(v: number, lo: number, hi: number) {
  const t = hi > lo ? Math.max(0, Math.min(1, (v - lo) / (hi - lo))) : 0;
  return `rgba(110,168,254,${(0.08 + 0.55 * t).toFixed(2)})`;
}

function VoicesTab() {
  const { data, err } = useLoad<Voices>(() => semApi.voices(), []);
  if (err) return <ErrorNote e={err} />;
  if (!data) return <p className="muted">Loading…</p>;
  const off = data.matrix.flatMap((r, i) => r.filter((_, j) => j !== i));
  const lo = Math.min(...off, 1), hi = Math.max(...off, 0);
  return (
    <div>
      <p className="muted">Each thinker's voice is the average of the vectors of all their passages. Cells show cosine similarity between two voices (1.00 is identical); shading is scaled to the off-diagonal range.</p>
      <table className="sem-matrix">
        <thead><tr><th />{data.thinkers.map((t) => <th key={t.id}>{t.name}</th>)}</tr></thead>
        <tbody>
          {data.thinkers.map((t, i) => (
            <tr key={t.id}><th>{t.name}</th>{data.matrix[i].map((v, j) => <td key={j} style={{ background: i === j ? 'var(--panel2)' : heat(v, lo, hi) }} title={`${t.name} and ${data.thinkers[j].name}`}>{v.toFixed(2)}</td>)}</tr>
          ))}
        </tbody>
      </table>
      <h3 style={{ marginTop: 18 }}>Nearest thinkers</h3>
      <div className="sem-concepts">
        {data.thinkers.map((t) => (
          <div key={t.id} className="panel" style={{ margin: 0 }}>
            <b>{t.name}</b>
            {(data.nearest[t.id] || []).map((n) => <div key={n.thinker_id} className="muted">{n.name} <span style={{ float: 'right' }}>{n.score.toFixed(2)}</span></div>)}
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- top concepts

function ConceptsTab({ onPick }: { onPick: (s: { preset: string; q: string }) => void }) {
  const thinkers = useThinkers();
  const [who, setWho] = useState('');
  const { data, err } = useLoad<Concepts>(() => semApi.concepts(who ? Number(who) : undefined), [who]);
  return (
    <div>
      <div className="sem-filters">
        <span>Key terms of</span>
        <select value={who} onChange={(e) => setWho(e.target.value)}>
          <option value="">the whole project</option>
          {thinkers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        {data && <span>over {data.scope.passages} of {data.scope.of} passages</span>}
      </div>
      <p className="muted small">Noun-like words and word pairs that stand out here compared with the rest of the project (tf-idf). The count is how many times the term occurs; click to search for passages about it.</p>
      <ErrorNote e={err} />
      <div className="sem-concepts">
        {data?.concepts.map((c) => (
          <button key={c.slug} className="sem-concept" onClick={() => onPick({ preset: c.slug, q: c.term })} title={c.thinkers.map((t) => `${t.name} ${t.n}`).join(' · ')}>
            <b>{c.term}</b><span className="n">{c.count} mentions · {c.passages} passages</span>
          </button>
        ))}
      </div>
      {data && data.concepts.length === 0 && <Empty title="No recurring terms yet">Terms need to occur in at least two passages.</Empty>}
    </div>
  );
}

export type { Clusters };
