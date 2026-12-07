import { useEffect, useMemo, useState } from 'react';
import { api } from '../../api';
import { ErrorNote, useDemo } from '../../common';
import type { Filters, ThinkerSummary } from '../../types';
import { defaultFilters, surname } from '../../types';
import type { PageProps } from '../registry';
import { Empty, useLoad } from '../ui';
import { DepthBadge } from '../engagement/depth';
import { compareApi } from './api';
import { Intersections, JaccardMatrix } from './Matrix';
import SplitCircle from './SplitCircle';
import UsagePanel from './UsagePanel';
import type { Comparison, SharedRow } from './types';
import './compare.css';
import PairMemos from '../memos/PairMemos';
import { ShareButton } from '../collab';

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

/** Pairs worth suggesting from the project's own thinkers: the most-cited first and second, then third and fourth
 * (mirrors default_pairs in backend/canon/features/compare). */
function quickPairs(ts: ThinkerSummary[]): ThinkerSummary[][] {
  const s = [...ts].sort((a, b) => (b.events - a.events) || (a.id - b.id));
  const out: ThinkerSummary[][] = [];
  for (let i = 0; i + 1 < s.length && out.length < 2; i += 2) out.push([s[i], s[i + 1]]);
  return out;
}

function SharedTable({ cmp, names, onPick, picked }: { cmp: Comparison; names: string[]; onPick: (id: number) => void; picked: number | null }) {
  const [key, setKey] = useState<'min' | 'sum' | 'name'>('min');
  const rows = useMemo(() => [...cmp.shared].sort((a, b) => key === 'name' ? a.name.localeCompare(b.name) : (b[key] - a[key]) || (b.sum - a.sum) || a.name.localeCompare(b.name)), [cmp, key]);
  const th = (k: typeof key, label: string) => <th className={k === 'name' ? '' : 'num'} onClick={() => setKey(k)}>{label}{key === k ? (k === 'name' ? ' ▲' : ' ▼') : ''}</th>;
  return (
    <>
      <h3>People both cite <span className="muted small">· {cmp.shared.length} shared; click a row to compare how each thinker uses them</span></h3>
      <table className="table cmp">
        <thead><tr>{th('name', 'Person')}{names.map((n) => <th key={n} className="num">{n} events / texts</th>)}{th('min', 'Min')}{th('sum', 'Sum')}<th>Held</th></tr></thead>
        <tbody>
          {rows.map((r: SharedRow) => (
            <tr key={r.person_id} className={picked === r.person_id ? 'sel' : ''} onClick={() => onPick(r.person_id)}>
              <td>{r.name}</td>
              {r.per_thinker.map((p) => <td key={p.thinker_id} className="num">{p.events} / {p.texts} <DepthBadge schema={cmp.schema} depth={p.depth} label={p.depth_label} showMethod={false} /></td>)}
              <td className="num"><b>{r.min}</b></td><td className="num">{r.sum}</td>
              <td>{r.held ? <span className="tag human" title="A thinker whose texts are held in this project">held</span> : r.known ? <span className="tag" title="Matched to an outside record or a thinker held elsewhere in the library">known</span> : <span className="muted">—</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

export default function ComparePage({ query, openReader }: PageProps) {
  const demo = useDemo();
  const ths = useLoad(() => api.thinkers(), []);
  const ids = useMemo(() => (query.get('t') || '').split(',').map(Number).filter((n, i, a) => n > 0 && a.indexOf(n) === i).slice(0, 6), [query]);
  const [filters, setFilters] = useState<Filters>(defaultFilters);
  const [view, setView] = useState<'detail' | 'overview'>('detail');
  const [picked, setPicked] = useState<number | null>(null);
  const go = (next: number[]) => { window.location.hash = next.length ? `#/compare?t=${next.join(',')}` : '#/compare'; };
  const ready = ids.length >= 2;
  const { data: cmp, err, loading } = useLoad(() => (ready ? compareApi.compare(ids, filters) : Promise.resolve(null)), [ids.join(','), JSON.stringify(filters), ready]);
  useEffect(() => setPicked(null), [ids.join(',')]);
  useEffect(() => { if (picked) document.getElementById('usage')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, [picked]);

  const all = ths.data || [];
  const nameOf = (id: number) => { const t = all.find((x) => x.id === id); return t ? surname(t.name) : `#${id}`; };
  const names = ids.map(nameOf);
  const byId: Record<number, string> = Object.fromEntries(ids.map((i) => [i, nameOf(i)]));
  const set = (p: Partial<Filters>) => setFilters((f) => ({ ...f, ...p }));
  const staticErr = demo && !!err;

  return (
    <div className="page wide cmp-page">
      <div className="eyebrow">Shared citation universes</div>
      <h1>Compare thinkers</h1>
      <p className="muted">Whom do two or more thinkers both cite, how much, and how deeply? Everything is counted from the citation events under the filters below; depth of engagement comes from each thinker's Engagement tab.</p>

      <div className="pickrow">
        {ids.map((id) => (
          <span key={id} className="pick">{nameOf(id)}<button aria-label={`Remove ${nameOf(id)}`} disabled={ids.length <= 2} onClick={() => go(ids.filter((x) => x !== id))}>✕</button></span>
        ))}
        {ids.length < 6 && !demo && (
          <select value="" onChange={(e) => e.target.value && go([...ids, Number(e.target.value)])}>
            <option value="">{ids.length ? 'Add a thinker…' : 'Pick the first thinker…'}</option>
            {all.filter((t) => !ids.includes(t.id)).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        )}
        {ids.length === 2 && <button className="btn sm" onClick={() => go([ids[1], ids[0]])} title="Swap sides">Swap</button>}
        {cmp && ready && <ShareButton kind="compare" title={`Shared universe: ${names.join(' ∩ ')}`} getSnapshot={() => cmp} />}
        <span className="spacer" />
        <label className="inline">At least <input type="number" min={1} disabled={demo} value={filters.min_events} onChange={(e) => set({ min_events: Math.max(1, Number(e.target.value) || 1) })} /> events</label>
        <label className="inline">Top <input type="number" min={1} max={500} disabled={demo} value={filters.top} onChange={(e) => set({ top: Math.max(1, Number(e.target.value) || 60) })} /> in the chart</label>
        <label className="inline">Years <input type="number" placeholder="from" disabled={demo} value={filters.year_from} onChange={(e) => set({ year_from: e.target.value })} /> – <input type="number" placeholder="to" disabled={demo} value={filters.year_to} onChange={(e) => set({ year_to: e.target.value })} /></label>
      </div>

      {!ready && (
        <Empty title="Pick two or more thinkers">
          {all.length < 2 ? 'This project needs at least two thinkers with texts. Add them on the Projects page.' : (
            <>Choose them above, or start with{' '}{quickPairs(all).map((p, i) => <span key={i}>{i > 0 && ' or '}<a href={`#/compare?t=${p.map((t) => t.id).join(',')}`}>{surname(p[0].name)} and {surname(p[1].name)}</a></span>)}.</>
          )}
        </Empty>
      )}
      {ready && staticErr && <div className="panel muted">The read-only demo includes the default comparisons only: {quickPairs(all).map((p, i) => <span key={i}>{i > 0 && ', '}<a href={`#/compare?t=${p.map((t) => t.id).join(',')}`}>{surname(p[0].name)} and {surname(p[1].name)}</a></span>)}. Install Canon to compare any thinkers.</div>}
      {!staticErr && <ErrorNote e={err} />}
      {ready && loading && !cmp && <p className="muted">Comparing…</p>}

      {cmp && ready && (
        <>
          <div className="cmp-stats">
            {ids.length === 2 && <span><b>Jaccard</b> · people {pct(cmp.jaccard.persons[0][1])} · works {pct(cmp.jaccard.works[0][1])}</span>}
            <span>{cmp.totals.shared} people cited by all of them · {cmp.totals.union} by any · {cmp.totals.shared_works} shared works</span>
            <span className="muted" title="Citations of a thinker's own work are not counted as shared">their citations of their own work are left out: {cmp.self_citations.map((s) => `${byId[s.thinker_id]} ${s.events}×`).join(', ')}</span>
          </div>
          {cmp.thinkers.map((t) => <span key={t.id} className="muted small" style={{ marginRight: 14 }}>{byId[t.id]}: {t.events.toLocaleString()} events to {t.persons} people in {t.texts} texts · {t.assessed} assessed for depth</span>)}

          {ids.length === 2 ? (
            <>
              <div className="seg right">
                <button className={view === 'detail' ? 'on' : ''} onClick={() => setView('detail')}>Detail</button>
                <button className={view === 'overview' ? 'on' : ''} onClick={() => setView('overview')}>Overview</button>
              </div>
              {cmp.shared.length ? <SplitCircle cmp={cmp} names={names} limit={filters.top} view={view} selected={picked} onSelect={setPicked} /> : <Empty title="No one is cited by both">Lower "at least N events" or widen the years.</Empty>}
              <div className="only">
                {cmp.only.map((o) => (
                  <div className="panel" key={o.thinker_id}>
                    <h3>Only {byId[o.thinker_id]} cites <span className="muted small">· {o.total} people, deepest engagement first</span></h3>
                    {o.persons.slice(0, 12).map((p) => (
                      <div className="orow" key={p.person_id}>
                        <span>{p.name}</span>
                        <span className="muted small">{p.events}× in {p.texts} text{p.texts === 1 ? '' : 's'}</span>
                        <DepthBadge schema={cmp.schema} depth={p.depth} label={p.depth_label} showMethod={false} />
                      </div>
                    ))}
                    {o.total > 12 && <p className="muted small">and {o.total - 12} more</p>}
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="two">
              <JaccardMatrix cmp={cmp} names={names} />
              <Intersections cmp={cmp} names={names} />
            </div>
          )}

          {picked != null && <UsagePanel ids={ids} personId={picked} filters={filters} names={byId} openReader={openReader} onClose={() => setPicked(null)} />}

          {cmp.shared.length > 0 && <SharedTable cmp={cmp} names={names} onPick={setPicked} picked={picked} />}

          <h3 style={{ marginTop: 22 }}>Works both cite <span className="muted small">· {cmp.shared_works.length} cited by all</span></h3>
          {cmp.shared_works.length === 0 ? <p className="muted">No single work is cited by all of them.</p> : (
            <table className="table cmp">
              <thead><tr><th>Work</th><th className="num">Year</th><th>By</th>{names.map((n) => <th key={n} className="num">{n} events / texts</th>)}<th className="num">Min</th><th className="num">Sum</th></tr></thead>
              <tbody>
                {cmp.shared_works.map((w) => (
                  <tr key={w.cited_work_id} onClick={() => w.person_id && setPicked(w.person_id)}>
                    <td>{w.title}</td><td className="num">{w.year ?? ''}</td><td>{w.person}</td>
                    {w.per_thinker.map((p) => <td key={p.thinker_id} className="num">{p.events} / {p.texts}</td>)}
                    <td className="num"><b>{w.min}</b></td><td className="num">{w.sum}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="muted note">{cmp.note}</p>
          {ids.length === 2 && <PairMemos a={ids[0]} b={ids[1]} />}
        </>
      )}
    </div>
  );
}
