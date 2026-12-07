import { useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { useAction, useLoad } from '../ui';
import { schoolsApi } from './api';
import { SuggestBox, TabProps } from './SchoolPage';

export default function TreeTab({ school, reloadSchool }: TabProps) {
  const demo = useDemo();
  const { data: idx, reload } = useLoad(() => schoolsApi.index(), []);
  const { busy, err, run } = useAction();
  const [parent, setParent] = useState('');
  const [child, setChild] = useState('');
  const [sub, setSub] = useState('');
  const [desc, setDesc] = useState(school.description);
  const others = (idx?.schools || []).filter((s) => s.id !== school.id);
  const done = () => { reload(); reloadSchool(); };
  const act = async (fn: () => Promise<unknown>) => { if (await run('x', fn) !== undefined) done(); };
  const del = async () => {
    if (!window.confirm(`Delete “${school.name}”? Its members and links are removed; the people stay in your corpus.`)) return;
    if (await run('del', () => schoolsApi.remove(school.id))) window.location.hash = '#/schools';
  };
  return (
    <>
      <ErrorNote e={err} />
      <div className="two-col">
        <div className="panel">
          <h3>Parents <span className="muted small">(schools this one sits under; several are allowed)</span></h3>
          {school.parents.map((p) => <div key={p.id} className="row-inline"><a href={`#/schools/${p.id}`}>{p.name}</a><span className="spacer" />{!demo && <button className="x" title="Unlink" onClick={() => act(() => schoolsApi.removeParent(school.id, p.id))}>×</button>}</div>)}
          {!school.parents.length && <div className="muted">None: a top-level school.</div>}
          {!demo && <div className="row-inline" style={{ marginTop: 8 }}><select value={parent} onChange={(e) => setParent(e.target.value)}><option value="">Add a parent…</option>{others.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
            <button className="btn sm" disabled={!parent || !!busy} onClick={() => act(async () => { await schoolsApi.addParent(school.id, Number(parent)); setParent(''); })}>Add parent</button></div>}
        </div>
        <div className="panel">
          <h3>Sub-schools</h3>
          {school.children.map((p) => <div key={p.id} className="row-inline"><a href={`#/schools/${p.id}`}>{p.name}</a><span className="spacer" />{!demo && <button className="x" title="Unlink" onClick={() => act(() => schoolsApi.removeChild(school.id, p.id))}>×</button>}</div>)}
          {!school.children.length && <div className="muted">None yet.</div>}
          {!demo && <>
            <div className="row-inline" style={{ marginTop: 8 }}><select value={child} onChange={(e) => setChild(e.target.value)}><option value="">Link an existing school…</option>{others.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
              <button className="btn sm" disabled={!child || !!busy} onClick={() => act(async () => { await schoolsApi.addChild(school.id, Number(child)); setChild(''); })}>Add sub-school</button></div>
            <div className="row-inline" style={{ marginTop: 8 }}><input value={sub} onChange={(e) => setSub(e.target.value)} placeholder="Or create a new sub-school" />
              <button className="btn sm" disabled={!sub.trim() || !!busy} onClick={() => act(async () => { await schoolsApi.create({ name: sub, parent_id: school.id }); setSub(''); })}>Create</button></div></>}
        </div>
      </div>
      <p className="muted small">A link that would make a cycle (a school under its own descendant) is refused with a message.</p>
      {!demo && (
        <>
          <div className="panel">
            <h3>Extend the tree</h3>
            <SuggestBox label="Suggest sub-schools and links" hint="Splits this school's members into co-citation strands and finds overlapping schools. Proposals go to the review queue."
              call={(useAi) => schoolsApi.suggest({ action: 'extend', school_id: school.id, use_ai: useAi })} after={done} />
          </div>
          <div className="panel">
            <h3>Details</h3>
            <label>Description<input value={desc} onChange={(e) => setDesc(e.target.value)} /></label>
            <div className="row-inline"><button className="btn" disabled={desc === school.description || !!busy} onClick={() => act(() => schoolsApi.patch(school.id, { description: desc }))}>Save description</button>
              <span className="muted small">Created by {school.created_by === 'ai' ? 'AI' : 'you'}{school.source ? ` · ${school.source}` : ''} · {school.created_at.slice(0, 10)}</span><span className="spacer" />
              <button className="btn sm" onClick={del} style={{ color: 'var(--red)' }}>Delete school</button></div>
          </div>
        </>)}
    </>
  );
}
