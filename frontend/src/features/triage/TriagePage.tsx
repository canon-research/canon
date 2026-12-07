import { useEffect, useMemo, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { Empty, useAction, useLoad } from '../ui';
import { EntitySpec, Options, Paper, Run, RunSummary, SchoolRow, triageApi } from './api';
import { CollectionsPanel, ResearchPanel, SaveToCollection, WatchesPanel } from './Panels';
import { ListView, MatrixView, SortKey } from './ResultsViews';
import { ago, COLORS, dur, shortName } from './util';
import './triage.css';

type Pick = EntitySpec & { label: string };
const key = (e: EntitySpec) => `${e.kind}:${e.id}`;

function EntityPicker({ options, taken, onPick, onClose }: { options: Options; taken: Set<string>; onPick: (e: Pick) => void; onClose: () => void }) {
  const [tab, setTab] = useState<'thinker' | 'person' | 'school' | 'topic'>('thinker');
  const [filter, setFilter] = useState('');
  const [schools, setSchools] = useState<SchoolRow[] | null>(null);
  const [cone, setCone] = useState(true);
  useEffect(() => {
    if (tab !== 'school' || schools || !options.schools_available) return;
    triageApi.schools().then((r) => setSchools((Array.isArray(r) ? r : []).filter((s) => s && typeof s.id === 'number'))).catch(() => setSchools([]));
  }, [tab, schools, options.schools_available]);
  const f = filter.toLowerCase();
  const items: { id: number; label: string; note: string; kind: Pick['kind'] }[] =
    tab === 'thinker' ? options.thinkers.map((t) => ({ id: t.id, label: t.name, note: `${t.held} held texts${t.known ? ` · ${t.known} known works` : ''}`, kind: 'person' as const }))
      : tab === 'person' ? options.persons.map((p) => ({ id: p.id, label: p.name, note: `${p.citations} citations in your texts`, kind: 'person' as const }))
        : tab === 'school' ? (schools || []).map((s) => ({ id: s.id, label: s.name, note: cone ? 'with sub-schools' : 'direct members only', kind: 'school' as const }))
          : options.collections.map((c) => ({ id: c.id, label: c.name, note: `${c.papers} papers`, kind: 'topic' as const }));
  return (
    <div className="panel slim tri-picker">
      <div className="row-inline">
        {([['thinker', 'Thinkers'], ['person', 'Cited people'], ['school', 'Schools'], ['topic', 'Collections']] as const).map(([k, l]) => (
          <button key={k} className={'chip' + (tab === k ? ' on' : '')} onClick={() => setTab(k)}>{l}</button>
        ))}
        <input placeholder="Filter" value={filter} onChange={(e) => setFilter(e.target.value)} />
        {tab === 'school' && <label className="small"><input type="checkbox" checked={cone} onChange={(e) => setCone(e.target.checked)} /> include sub-schools</label>}
        <span className="spacer" /><button className="btn sm" onClick={onClose}>Close</button>
      </div>
      {tab === 'school' && !options.schools_available && <div className="muted small" style={{ margin: 8 }}>Schools are not available in this install.</div>}
      {tab === 'school' && options.schools_available && schools && schools.length === 0 && <div className="muted small" style={{ margin: 8 }}>No schools yet.</div>}
      <div className="tri-pick-list">
        {items.filter((i) => !f || i.label.toLowerCase().includes(f)).slice(0, 80).map((i) => {
          const spec: Pick = { kind: i.kind, id: i.id, label: i.label, ...(i.kind === 'school' ? { cone } : {}) };
          const on = taken.has(key(spec));
          return <button key={key(spec)} className="tri-pick" disabled={on} onClick={() => onPick(spec)}><b>{i.label}</b> <span className="muted small">{on ? 'already chosen' : i.note}</span></button>;
        })}
      </div>
    </div>
  );
}

function ProfileAuthors({ papers, onPick }: { papers: Paper[]; onPick: (name: string) => void }) {
  const rows = useMemo(() => {
    const m = new Map<string, number>();
    papers.forEach((p) => p.authors.forEach((a) => m.set(a, (m.get(a) || 0) + 1)));
    return [...m.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  }, [papers]);
  const top = rows.slice(0, 50);
  const max = top[0]?.[1] || 1;
  return (
    <div className="panel slim tri-authors">
      <div className="eyebrow">Authors who appear most among the {papers.length.toLocaleString()} papers shown ({top.length} of {rows.length.toLocaleString()} distinct)</div>
      <div className="tri-author-grid">
        {top.map(([a, n]) => (
          <button key={a} className="tri-author" onClick={() => onPick(a)} title="Filter the list to this author">
            <span className="bar"><i style={{ width: `${(100 * n) / max}%`, background: 'var(--accent)' }} /></span> {a} <span className="muted">{n}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export default function TriagePage({ query }: { query: URLSearchParams }) {
  const demo = useDemo();
  const { data: options, err: oerr, reload: reloadOptions } = useLoad(() => triageApi.options(), []);
  const { data: runs, err: rerr, reload: reloadRuns } = useLoad(() => triageApi.runs(), []);
  const [runId, setRunId] = useState<number | null>(query.get('run') ? Number(query.get('run')) : null);
  const [run, setRun] = useState<Run | null>(null);
  const [seed, setSeed] = useState<Pick | null>(null);
  const [comps, setComps] = useState<Pick[]>([]);
  const [picking, setPicking] = useState<'seed' | 'comp' | null>(null);
  const [minE, setMinE] = useState(2);
  const [mode, setMode] = useState<'all' | 'strict'>('all');
  const [show, setShow] = useState<'all' | 'in_db' | 'external'>('all');
  const [q, setQ] = useState('');
  const [view, setView] = useState<'list' | 'matrix'>('list');
  const [sort, setSort] = useState<SortKey | null>(null);
  const [mkeys, setMkeys] = useState<SortKey[]>([]);
  const [breadth, setBreadth] = useState<number | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [authors, setAuthors] = useState(false);
  const { busy, err, run: act } = useAction();

  // pick the newest saved run first (or the one named in the link)
  useEffect(() => { if (runId == null && runs && runs.length) setRunId(runs[0].id); }, [runs, runId]);
  // seed the pickers from a thinker once
  useEffect(() => { if (!seed && options && options.thinkers[0] && !runId) setSeed({ kind: 'person', id: options.thinkers[0].id, label: options.thinkers[0].name }); }, [options, seed, runId]);
  // load the run, and reload when the server-side filters change (the demo is filtered locally instead)
  useEffect(() => {
    if (runId == null) return;
    const t = setTimeout(() => { triageApi.run(runId, { show, q }).then(setRun).catch(() => setRun(null)); }, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [runId, show, q]);
  useEffect(() => {
    if (!run) return;
    setMinE(Math.max(run.params.min_entities, 1)); setMode(run.params.mode === 'strict' ? 'strict' : 'all'); setSelected(new Set()); setBreadth(null);
    const ents = run.params.entities.map((e, i) => ({ ...e, label: run.entities[i]?.label || e.label || '' } as Pick));
    setSeed(ents[0] || null); setComps(ents.slice(1));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.id, run?.computed_at]);

  const n = run?.entities.length || 1;
  const papers = useMemo(() => {
    if (!run) return [];
    const needle = q.trim().toLowerCase();
    let rows = run.papers.filter((p) => p.breadth >= minE && (mode === 'all' || p.breadth === n)
      && (show === 'all' || (show === 'in_db') === p.in_db) && (breadth == null || p.breadth === breadth)
      && (!needle || p.title.toLowerCase().includes(needle) || p.authors.some((a) => a.toLowerCase().includes(needle))));
    if (sort) {
      const v = (p: Paper): number | string => sort.col === 'title' ? p.title.toLowerCase() : sort.col === 'relevance' ? p.relevance ?? -1 : sort.col === 'year' ? p.year ?? 0
        : (p as unknown as Record<string, number>)[sort.col];
      rows = [...rows].sort((a, b) => (v(a) < v(b) ? -1 : v(a) > v(b) ? 1 : 0) * -sort.dir);
    }
    return rows;
  }, [run, minE, mode, show, q, breadth, sort, n]);

  const specs = (): EntitySpec[] => [seed, ...comps].filter(Boolean).map((e) => ({ kind: e!.kind, id: e!.id, label: e!.label, ...(e!.kind === 'school' ? { cone: e!.cone } : {}) }));
  const total = specs().length;
  const runNow = () => act('run', async () => {
    const r = await triageApi.createRun(specs(), Math.min(minE, Math.max(total, 1)), mode);
    setRun(r); setRunId(r.id); setBreadth(null); reloadRuns();
  });
  const differs = !!run && (minE < run.params.min_entities || JSON.stringify(specs().map((e) => key(e))) !== JSON.stringify(run.params.entities.map((e) => key(e))));
  const recompute = () => act('recompute', async () => {
    if (differs) { await runNow(); return; }
    setRun(await triageApi.recompute(run!.id)); reloadRuns();
  });
  const taken = new Set([seed, ...comps].filter(Boolean).map((e) => key(e!)));
  const refs = selected.size ? [...selected] : papers.map((p) => p.ref);
  const toggle = (ref: string) => setSelected((s) => { const x = new Set(s); if (x.has(ref)) x.delete(ref); else x.add(ref); return x; });

  const chip = (e: Pick, i: number, remove?: () => void) => (
    <span key={key(e)} className="chip on tri-ent" style={{ borderLeft: `4px solid ${COLORS[i % COLORS.length]}` }}>
      {e.label}{e.kind !== 'person' && <span className="n">{e.kind === 'topic' ? 'collection' : 'school'}</span>}
      {remove && <button className="x btn sm" title="Remove" onClick={remove}>×</button>}
    </span>
  );

  return (
    <div className="page wide">
      <div className="eyebrow">Analysis</div>
      <h1>Secondary literature</h1>
      <p className="muted">Rank papers by how many works of the people, schools or collections you choose they cite. Papers are the texts you hold ("In DB") plus outside papers in your locally harvested citation graph ("External").
        {options && <> Right now that is {options.tiers.held_texts} held texts, {options.tiers.known_works.toLocaleString()} known works and {options.tiers.known_papers.toLocaleString()} outside papers.</>}</p>
      <ErrorNote e={oerr || rerr || err} />

      {!demo && options && (
        <div className="panel">
          <div className="chiprow"><span className="rowlabel tri-lab">Analyzing from</span>
            {seed ? chip(seed, 0) : <span className="muted">choose a starting person, school or collection</span>}
            <button className="btn sm" onClick={() => setPicking(picking === 'seed' ? null : 'seed')}>{seed ? 'Change' : 'Choose'}</button>
          </div>
          <div className="chiprow"><span className="rowlabel tri-lab">Comparing with</span>
            {comps.map((c, i) => chip(c, i + 1, () => setComps(comps.filter((x) => key(x) !== key(c)))))}
            <button className="btn sm" onClick={() => setPicking(picking === 'comp' ? null : 'comp')}>+ Add</button>
          </div>
          {picking && <EntityPicker options={options} taken={taken} onClose={() => setPicking(null)}
            onPick={(e) => { if (picking === 'seed') setSeed(e); else setComps([...comps, e]); setPicking(null); }} />}
          <div className="row-inline" style={{ marginTop: 8 }}>
            <button className="btn primary" disabled={total < 1 || !!busy} onClick={runNow}>{busy === 'run' ? 'Computing…' : total > 1 ? `Compare ${total} entities` : 'Rank papers citing this entity'}</button>
            {runs && runs.length > 0 && (
              <><span className="small muted">or open a saved run</span>
                <select value={runId ?? ''} onChange={(e) => setRunId(Number(e.target.value))}>
                  {runs.map((r: RunSummary) => <option key={r.id} value={r.id}>{r.name} · {r.paper_count.toLocaleString()} papers · {ago(r.computed_at)}</option>)}
                </select>
                {run && <button className="btn sm no" onClick={() => { if (window.confirm('Delete this saved run?')) triageApi.deleteRun(run.id).then(() => { setRun(null); setRunId(null); reloadRuns(); }); }}>Delete run</button>}</>
            )}
          </div>
        </div>
      )}
      {demo && run && <div className="panel slim muted">Read-only demo: a saved run over the four sample thinkers, using only the texts held in the corpus. Install Canon to compare your own people, schools and collections, and to harvest the outside literature.</div>}

      {!run && options && <Empty title="No ranking yet">Choose who to analyse and press the button above. With only your held texts the ranking works offline; harvest a thinker's citations (Coverage tab on their page) to bring in outside papers.</Empty>}

      {run && (
        <>
          <div className="panel tri-strip">
            <div className="tri-big">{run.total.toLocaleString()}<span> papers cite at least {run.params.min_entities} of {n} {n === 1 ? 'entity' : 'entities'}{run.params.mode === 'strict' ? ', all of them' : ''}</span></div>
            <div className="tri-cells">
              {run.entities.map((e, i) => (
                <span key={e.kind + e.id} className="tri-cell" style={{ borderColor: COLORS[i % COLORS.length], background: `${COLORS[i % COLORS.length]}22` }}>
                  <b>{shortName(e.label)}</b><span className="muted small">{e.kind === 'person' ? 'person' : e.kind === 'school' ? `school · ${e.persons} people` : 'collection'}{e.seed ? ' · seed' : ''}</span>
                </span>
              ))}
            </div>
            <div className="small muted">Computed {ago(run.computed_at)} in {dur(run.duration_ms)} · ranked set capped at {run.cap.toLocaleString()}{run.capped ? ' (reached)' : ''} · {run.papers.filter((p) => p.in_db).length.toLocaleString()} held, {run.papers.filter((p) => !p.in_db).length.toLocaleString()} external{' '}
              {!demo && <button className="btn sm" disabled={!!busy} onClick={recompute}>{busy === 'recompute' || busy === 'run' ? 'Computing…' : differs ? 'Recompute with these settings' : 'Recompute'}</button>}</div>
          </div>

          <div className="panel slim tri-controls">
            <label className="small">Min entities <select value={minE} onChange={(e) => setMinE(Number(e.target.value))}>{Array.from({ length: n }, (_, i) => i + 1).map((i) => <option key={i} value={i}>{i}+</option>)}</select></label>
            <label className="small">Mode <select value={mode} onChange={(e) => setMode(e.target.value as 'all' | 'strict')}><option value="all">Show all</option><option value="strict">Strict: cite all {n}</option></select></label>
            <label className="small">Show <select value={show} onChange={(e) => setShow(e.target.value as 'all' | 'in_db' | 'external')}><option value="all">All</option><option value="in_db">In DB (held)</option><option value="external">External</option></select></label>
            <input placeholder="Search titles and authors" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 220 }} />
            <button className={'btn' + (authors ? ' active' : '')} onClick={() => setAuthors(!authors)} title="Which authors appear most among these papers">Profile Authors ({Math.min(50, new Set(papers.flatMap((p) => p.authors)).size)}/50)</button>
            {!demo && <SaveToCollection options={options} refs={refs} onSaved={reloadOptions} />}
            <span className="spacer" />
            <div className="tabs tri-views">
              <a className={view === 'list' ? 'active' : ''} onClick={() => setView('list')}>List</a>
              <a className={view === 'matrix' ? 'active' : ''} onClick={() => setView('matrix')}>Coverage matrix</a>
            </div>
          </div>
          {differs && minE < run.params.min_entities && <div className="small muted">This run only kept papers citing {run.params.min_entities} or more entities. Recompute to include fewer.</div>}
          {authors && <ProfileAuthors papers={papers} onPick={(a) => { setQ(a); setAuthors(false); }} />}

          <ResearchPanel run={run} options={options} onRun={(r) => { setRun(r); reloadOptions(); }} />

          <div className="small muted" style={{ margin: '6px 0' }}>{papers.length.toLocaleString()} paper{papers.length === 1 ? '' : 's'} in this view{selected.size ? ` · ${selected.size} ticked` : ''}</div>
          {view === 'list'
            ? <ListView runId={run.id} papers={papers} entities={run.entities} sort={sort} setSort={setSort} selected={selected} toggle={toggle} options={options} reload={reloadOptions} matchedTotal={run.matching} />
            : <MatrixView runId={run.id} papers={papers} entities={run.entities} histogram={run.histogram} breadthFilter={breadth} setBreadthFilter={setBreadth} keys={mkeys} setKeys={setMkeys} />}
        </>
      )}

      <CollectionsPanel options={options} reloadOptions={reloadOptions} />
      <WatchesPanel />
    </div>
  );
}
