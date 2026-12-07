import { useState } from 'react';
import { ErrorNote } from '../../common';
import { engagementApi } from './api';
import { notifyEngagement } from './depth';
import type { Schema } from './types';

interface DRow { label: string; weight: string }
interface RRow { label: string; cues: string }

/** Create or edit a schema: an ordered depth scale (deepest first) and a vocabulary of relation labels with optional cue phrases. */
function Form({ base, editing, onDone }: { base: Schema; editing: boolean; onDone: () => void }) {
  const [name, setName] = useState(editing ? base.name : `${base.name} (copy)`);
  const [depths, setDepths] = useState<DRow[]>(base.depths.filter((d) => d.key !== 'not_assessed').map((d) => ({ label: d.label, weight: String(d.weight) })));
  const [rels, setRels] = useState<RRow[]>(base.relations.map((r) => ({ label: r.label, cues: (r.cues || []).join(', ') })));
  const [err, setErr] = useState<unknown>(null);
  const save = async () => {
    setErr(null);
    const body = {
      name, depths: depths.filter((d) => d.label.trim()).map((d) => ({ label: d.label.trim(), weight: d.weight === '' ? undefined : Number(d.weight) })),
      relations: rels.filter((r) => r.label.trim()).map((r) => ({ label: r.label.trim(), cues: r.cues.split(',').map((c) => c.trim()).filter(Boolean) })),
    };
    try {
      if (editing) await engagementApi.updateSchema(base.id, body); else await engagementApi.createSchema(body);
      notifyEngagement(); onDone();
    } catch (e) { setErr(e); }
  };
  const move = (i: number, d: number) => setDepths((x) => { const n = [...x]; const j = i + d; if (j < 0 || j >= n.length) return x; [n[i], n[j]] = [n[j], n[i]]; return n; });
  return (
    <div className="panel">
      <label>Schema name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <div className="sed">
        <div>
          <div className="eyebrow">Depth scale · deepest first · weight counts in "importance"</div>
          {depths.map((d, i) => (
            <div className="r" key={i}>
              <input value={d.label} placeholder="Level name" onChange={(e) => setDepths(depths.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
              <input className="w" type="number" step="0.1" min="0" value={d.weight} title="Weight (deepest = highest)" onChange={(e) => setDepths(depths.map((x, j) => (j === i ? { ...x, weight: e.target.value } : x)))} />
              <button className="btn sm" onClick={() => move(i, -1)} disabled={i === 0} aria-label="Move up">↑</button>
              <button className="btn sm" onClick={() => move(i, 1)} disabled={i === depths.length - 1} aria-label="Move down">↓</button>
              <button className="btn sm" onClick={() => setDepths(depths.filter((_, j) => j !== i))} disabled={depths.length <= 2} aria-label="Remove level">✕</button>
            </div>
          ))}
          <button className="btn sm" onClick={() => setDepths([...depths, { label: '', weight: '0.1' }])} disabled={depths.length >= 8}>Add level</button>
          <p className="muted small">"Not assessed" is always available. 2 to 8 levels.</p>
        </div>
        <div>
          <div className="eyebrow">Relation labels · cue phrases the rule-based classifier looks for (comma separated, * matches a few words)</div>
          {rels.map((r, i) => (
            <div className="r" key={i}>
              <input value={r.label} placeholder="Label" onChange={(e) => setRels(rels.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
              <input className="cues" value={r.cues} placeholder="cue phrases" onChange={(e) => setRels(rels.map((x, j) => (j === i ? { ...x, cues: e.target.value } : x)))} />
              <button className="btn sm" onClick={() => setRels(rels.filter((_, j) => j !== i))} disabled={rels.length <= 1} aria-label="Remove label">✕</button>
            </div>
          ))}
          <button className="btn sm" onClick={() => setRels([...rels, { label: '', cues: '' }])} disabled={rels.length >= 16}>Add label</button>
        </div>
      </div>
      <ErrorNote e={err} />
      <div className="row" style={{ marginTop: 10, display: 'flex', gap: 8 }}>
        <button className="btn primary" onClick={save}>{editing ? 'Save schema' : 'Create schema'}</button>
        <button className="btn" onClick={onDone}>Cancel</button>
      </div>
    </div>
  );
}

export default function SchemaEditor({ schemas, active, onChange }: { schemas: Schema[]; active: number; onChange: () => void }) {
  const [form, setForm] = useState<{ base: Schema; editing: boolean } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const done = () => { setForm(null); onChange(); };
  const act = async (fn: () => Promise<unknown>) => { setErr(null); try { await fn(); notifyEngagement(); onChange(); } catch (e) { setErr(e); } };
  return (
    <div>
      <ErrorNote e={err} />
      <div className="schema-list">
        {schemas.map((s) => (
          <div key={s.id} className={'schema-row' + (s.id === active ? ' on' : '')}>
            <b>{s.name}</b>
            <span className="muted small">{s.depths.length - 1} levels · {s.relations.length} labels{s.is_default ? ' · built in' : ''}</span>
            <span className="spacer" />
            {s.id === active ? <span className="tag">active</span> : <button className="btn sm" onClick={() => act(() => engagementApi.activate(s.id))}>Use this schema</button>}
            <button className="btn sm" onClick={() => setForm({ base: s, editing: false })}>Copy…</button>
            {!s.is_default && <button className="btn sm" onClick={() => setForm({ base: s, editing: true })}>Edit</button>}
            {!s.is_default && s.id !== active && <button className="btn sm" onClick={() => window.confirm(`Delete "${s.name}" and its judgments?`) && act(() => engagementApi.deleteSchema(s.id))}>Delete</button>}
          </div>
        ))}
      </div>
      {form && <Form key={form.base.id + String(form.editing)} base={form.base} editing={form.editing} onDone={done} />}
      <p className="muted small">Judgments belong to the schema they were made with. Switching schema shows that schema's judgments; run the classifier to fill a new one.</p>
    </div>
  );
}
