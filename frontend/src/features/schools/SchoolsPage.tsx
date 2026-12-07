import { useMemo, useState } from 'react';
import { api } from '../../api';
import type { ThinkerSummary } from '../../types';
import { ErrorNote, useDemo } from '../../common';
import { useProject } from '../project';
import { projectsApi } from '../projectsApi';
import { Empty, useAction, useLoad } from '../ui';
import type { PageProps } from '../registry';
import { PersonHit, schoolsApi, SchoolRow, SuggestResult } from './api';
import { Dot, EngineLine, SuggestResultView } from './shared';
import SchoolPage from './SchoolPage';

export default function SchoolsPage(props: PageProps) {
  const id = Number(props.seg[1]);
  return id ? <SchoolPage id={id} tab={props.seg[2] || 'members'} openReader={props.openReader} /> : <SchoolIndex />;
}

type View = 'grid' | 'list' | 'tree';
const THIN = 4;

function SchoolIndex() {
  const demo = useDemo();
  const { project, refresh } = useProject();
  const { data, err, reload } = useLoad(() => schoolsApi.index(), []);
  const { data: status, reload: reloadStatus } = useLoad(() => schoolsApi.status(), []);
  const { busy, err: aerr, run } = useAction();
  const [view, setView] = useState<View>('grid');
  const [thin, setThin] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<number>>(new Set());
  const [name, setName] = useState('');
  const [result, setResult] = useState<SuggestResult | null>(null);
  const [useAi, setUseAi] = useState(true);

  const all = data?.schools || [];
  const byId = useMemo(() => new Map(all.map((s) => [s.id, s])), [all]);
  const shown = useMemo(() => all.filter((s) => !thin || s.member_count <= THIN), [all, thin]);
  const c = data?.counts;

  const suggest = async (body: Parameters<typeof schoolsApi.suggest>[0]) => {
    const r = await run('suggest', () => schoolsApi.suggest({ ...body, use_ai: useAi }));
    if (r) { setResult(r); reload(); reloadStatus(); await refresh(); }
  };
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const s = await run('create', () => schoolsApi.create({ name }));
    if (s) window.location.hash = `#/schools/${s.id}`;
  };
  const toggleAutopilot = async () => {
    if (!project) return;
    await run('auto', () => projectsApi.patch(project.id, { autopilot: !project.autopilot }));
    await refresh(); reloadStatus();
  };

  return (
    <div className="page wide">
      <div className="eyebrow">Analysis</div>
      <h1>Schools of thought</h1>
      <p className="sch-counts">
        {c ? <><b>{c.trees}</b> school trees · <b>{c.standalone}</b> standalone · <b>{c.edges}</b> edges</> : '…'}
        {c && <span> ({c.schools} schools; an edge links a school to a sub-school, and a school can sit under several parents)</span>}
      </p>
      <ErrorNote e={err || aerr} />

      <div className="panel slim sch-auto">
        <button className={'switch' + (project?.autopilot ? ' on' : '')} disabled={demo || !project || !!busy} onClick={toggleAutopilot} title="Standing authority for AI changes"><i /></button>
        <span>
          <b>Autopilot {project?.autopilot ? 'ON' : 'OFF'}</b> · {project?.autopilot
            ? 'Standing authority is on — proposed tree changes apply at once, and each can be undone'
            : 'Standing authority is off — every proposed tree change queues for your click'}
          {' · '}<a href="#/queue">{status?.pending ?? 0} awaiting approval</a> · {status?.auto_applied ?? 0} auto-applied · <a href="#/queue">undo</a>
        </span>
      </div>

      {!demo && (
        <div className="panel">
          <h3>Build trees with AI help</h3>
          <EngineLine useAi={useAi} setUseAi={setUseAi} />
          <AiActions all={all} busy={!!busy} onRun={suggest} />
          {result && <SuggestResultView r={result} onClose={() => setResult(null)} />}
          <hr />
          <form className="row-inline" onSubmit={create}>
            <b>New school</b>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name of the school" style={{ width: 280 }} />
            <button className="btn primary" disabled={!name.trim() || !!busy}>Create school</button>
            <span className="muted">Add members and parents on its page.</span>
          </form>
        </div>
      )}

      <div className="row-inline" style={{ margin: '12px 0' }}>
        <div className="chiprow" style={{ margin: 0 }}>
          {(['grid', 'list', 'tree'] as View[]).map((v) => <button key={v} className={'chip' + (view === v ? ' on' : '')} onClick={() => setView(v)}>{v[0].toUpperCase() + v.slice(1)}</button>)}
        </div>
        {view === 'tree' && <>
          <button className="btn sm" onClick={() => setCollapsed(new Set())}>Expand all</button>
          <button className="btn sm" onClick={() => setCollapsed(new Set(all.filter((s) => s.child_ids.length).map((s) => s.id)))}>Collapse all</button>
        </>}
        <label className="inline" title={`Show only schools with ${THIN} or fewer direct members, the ones worth fleshing out`}>
          <input type="checkbox" checked={thin} onChange={(e) => setThin(e.target.checked)} /> Thin ≤{THIN}
        </label>
        <span className="muted">{shown.length} of {all.length} schools</span>
      </div>

      {data && !all.length && <Empty title="No schools yet">Create one above, or let the AI actions propose a first tree from your held texts.</Empty>}
      {view === 'grid' && <div className="cards">{shown.map((s) => <SchoolCard key={s.id} s={s} byId={byId} />)}</div>}
      {view === 'list' && shown.length > 0 && (
        <table className="table sch-table">
          <thead><tr><th>School</th><th>Parents</th><th>Sub-schools</th><th className="num">Members (direct)</th><th className="num">People in cone</th><th>Created by</th></tr></thead>
          <tbody>{shown.map((s) => (
            <tr key={s.id} onClick={() => { window.location.hash = `#/schools/${s.id}`; }}>
              <td><Dot color={s.color} /><a href={`#/schools/${s.id}`}>{s.name}</a></td>
              <td>{s.parent_ids.map((p) => byId.get(p)?.name).join(', ') || <span className="muted">none (root)</span>}</td>
              <td className="num">{s.child_ids.length}</td><td className="num">{s.member_count}</td><td className="num">{s.cone_count}</td>
              <td>{s.created_by === 'ai' ? <span className="ai">AI</span> : 'you'}</td>
            </tr>))}</tbody>
        </table>
      )}
      {view === 'tree' && <TreeView all={all} byId={byId} thin={thin} collapsed={collapsed} setCollapsed={setCollapsed} />}
    </div>
  );
}

function SchoolCard({ s, byId }: { s: SchoolRow; byId: Map<number, SchoolRow> }) {
  return (
    <a className="card sch-card" href={`#/schools/${s.id}`}>
      <div className="card-name"><Dot color={s.color} />{s.name}{s.created_by === 'ai' && <span className="ai" style={{ marginLeft: 8 }}>AI</span>}</div>
      <p>{s.description || 'No description yet.'}</p>
      <div className="card-stats"><span><b>{s.member_count}</b> members</span><span><b>{s.cone_count}</b> people incl. sub-schools</span><span><b>{s.child_ids.length}</b> sub-schools</span></div>
      <div className="muted small">{s.parent_ids.length ? `Under ${s.parent_ids.map((p) => byId.get(p)?.name).join(' and ')}` : 'Top level'}</div>
    </a>
  );
}

function TreeView({ all, byId, thin, collapsed, setCollapsed }: {
  all: SchoolRow[]; byId: Map<number, SchoolRow>; thin: boolean; collapsed: Set<number>; setCollapsed: (s: Set<number>) => void;
}) {
  const ok = (s: SchoolRow, seen: Set<number> = new Set()): boolean => {
    if (!thin || s.member_count <= THIN) return true;
    if (seen.has(s.id)) return false;
    seen.add(s.id);
    return s.child_ids.some((c) => { const k = byId.get(c); return !!k && ok(k, seen); });
  };
  const toggle = (id: number) => { const n = new Set(collapsed); if (n.has(id)) n.delete(id); else n.add(id); setCollapsed(n); };
  const node = (s: SchoolRow, parent: number | null): React.ReactNode => {
    const kids = s.child_ids.map((c) => byId.get(c)).filter((k): k is SchoolRow => !!k && ok(k));
    const open = !collapsed.has(s.id);
    const others = s.parent_ids.filter((p) => p !== parent).map((p) => byId.get(p)?.name).filter(Boolean);
    return (
      <li key={`${parent}-${s.id}`}>
        <div className="sch-node">
          <button className="caret-btn" onClick={() => kids.length && toggle(s.id)} aria-label={open ? 'Collapse' : 'Expand'}>{kids.length ? (open ? '▾' : '▸') : ''}</button>
          <Dot color={s.color} /><a href={`#/schools/${s.id}`}>{s.name}</a>
          <span className="muted small">{s.member_count} members · {s.cone_count} in cone</span>
          {s.created_by === 'ai' && <span className="ai">AI</span>}
          {others.length > 0 && <span className="also" title="A school can have several parents">also under {others.join(', ')}</span>}
        </div>
        {open && kids.length > 0 && <ul className="sch-tree">{kids.map((k) => node(k, s.id))}</ul>}
      </li>
    );
  };
  const roots = all.filter((s) => !s.parent_ids.length && ok(s));
  return <div className="panel"><ul className="sch-tree root">{roots.map((r) => node(r, null))}</ul></div>;
}

function AiActions({ all, busy, onRun }: { all: SchoolRow[]; busy: boolean; onRun: (b: Parameters<typeof schoolsApi.suggest>[0]) => void }) {
  const [phrase, setPhrase] = useState('');
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<PersonHit[]>([]);
  const [chosen, setChosen] = useState<PersonHit | null>(null);
  const { data: thinkers } = useLoad<ThinkerSummary[]>(() => api.thinkers(), []);
  const [picked, setPicked] = useState<number[]>([]);
  const [target, setTarget] = useState('');
  const search = (v: string) => { setQ(v); setChosen(null); if (v.trim().length >= 2) schoolsApi.people(v, 0).then(setHits).catch(() => setHits([])); else setHits([]); };
  return (
    <div className="sch-actions" style={{ marginTop: 10 }}>
      <div className="box">
        <h4>Discover school of thought</h4>
        <p>Type a phrase; the people most cited where your texts discuss it become a proposed school.</p>
        <div className="row-inline"><input value={phrase} onChange={(e) => setPhrase(e.target.value)} placeholder="A phrase the school is known for" />
          <button className="btn" disabled={busy || !phrase.trim()} onClick={() => onRun({ action: 'discover', phrase, use_ai: true })}>Discover</button></div>
      </div>
      <div className="box">
        <h4>Derive from entity</h4>
        <p>Pick a person; a school forms around them and the people co-cited with them.</p>
        <div className="row-inline"><input value={chosen ? chosen.name : q} onChange={(e) => search(e.target.value)} placeholder="Search persons…" />
          <button className="btn" disabled={busy || !chosen} onClick={() => chosen && onRun({ action: 'derive', person_id: chosen.person_id, use_ai: true })}>Derive</button></div>
        {!chosen && hits.length > 0 && <div className="sch-pick" style={{ marginTop: 6 }}>{hits.slice(0, 8).map((h) => <button key={h.person_id} className="chip" onClick={() => setChosen(h)}>{h.name}</button>)}</div>}
      </div>
      <div className="box">
        <h4>Grow from thinkers</h4>
        <p>Choose thinkers whose texts you hold; proposes a school with them and who they are co-cited with.</p>
        <div className="sch-pick">{(thinkers || []).map((t) => (
          <label key={t.id} className="inline"><input type="checkbox" checked={picked.includes(t.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, t.id] : picked.filter((x) => x !== t.id))} />{t.name}</label>))}</div>
        <button className="btn" style={{ marginTop: 6 }} disabled={busy || !picked.length} onClick={() => onRun({ action: 'grow', thinker_ids: picked, use_ai: true })}>Grow</button>
      </div>
      <div className="box">
        <h4>Extend the tree</h4>
        <p>Propose sub-schools by splitting a school's members into co-citation strands, and links to overlapping schools.</p>
        <div className="row-inline"><select value={target} onChange={(e) => setTarget(e.target.value)}><option value="">Choose a school…</option>{all.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.member_count})</option>)}</select>
          <button className="btn" disabled={busy || !target} onClick={() => onRun({ action: 'extend', school_id: Number(target), use_ai: true })}>Extend</button></div>
      </div>
    </div>
  );
}
