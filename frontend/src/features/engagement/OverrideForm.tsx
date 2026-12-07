import { useState } from 'react';
import { ErrorNote } from '../../common';
import { engagementApi } from './api';
import { notifyEngagement } from './depth';
import type { Judgment, Schema } from './types';

/** A person's decision about depth and relation labels. Saving marks the judgment "human": re-runs leave it alone. */
export default function OverrideForm({ thinkerId, personId, citedWorkId, schema, current, onSaved, onCancel }: {
  thinkerId: number; personId: number; citedWorkId?: number | null; schema: Schema; current: Judgment | null;
  onSaved: (j: Judgment | null) => void; onCancel: () => void;
}) {
  const levels = schema.depths;
  const [depth, setDepth] = useState(current?.depth || levels[0]?.key || 'not_assessed');
  const [rels, setRels] = useState<Record<string, number[]>>(Object.fromEntries((current?.relations || []).map((r) => [r.label, r.event_ids])));
  const [why, setWhy] = useState(current?.status === 'human' ? current.rationale : '');
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const toggle = (k: string) => setRels((r) => { const n = { ...r }; if (k in n) delete n[k]; else n[k] = []; return n; });
  const save = async () => {
    setBusy(true); setErr(null);
    try {
      const j = await engagementApi.override(thinkerId, {
        person_id: personId, cited_work_id: citedWorkId ?? null, depth,
        relations: Object.entries(rels).map(([label, event_ids]) => ({ label, event_ids })),
        rationale: why.trim() || (current?.rationale ?? ''),
      });
      notifyEngagement(); onSaved(j);
    } catch (e) { setErr(e); }
    setBusy(false);
  };
  const revert = async () => {
    if (!current) return;
    setBusy(true); setErr(null);
    try { const r = await engagementApi.revert(current.id); notifyEngagement(); onSaved('id' in r ? (r as Judgment) : null); } catch (e) { setErr(e); }
    setBusy(false);
  };
  return (
    <div className="ovr">
      <div className="eyebrow">Your judgment · replaces the automatic one and is kept on re-runs</div>
      <label className="inline">Depth of engagement
        <select value={depth} onChange={(e) => setDepth(e.target.value)}>{levels.map((d) => <option key={d.key} value={d.key}>{d.label}</option>)}</select>
      </label>
      <div className="chips">
        {schema.relations.map((r) => <button key={r.key} type="button" className={'chip' + (r.key in rels ? ' on' : '')} onClick={() => toggle(r.key)}>{r.label}</button>)}
      </div>
      <textarea placeholder="Why (optional): your reasoning, shown in place of the automatic rationale" value={why} onChange={(e) => setWhy(e.target.value)} />
      <ErrorNote e={err} />
      <div className="row">
        <button className="btn primary sm" onClick={save} disabled={busy}>Save as my judgment</button>
        <button className="btn sm" onClick={onCancel} disabled={busy}>Cancel</button>
        <span className="spacer" />
        {current && <button className="link small" onClick={revert} disabled={busy} title="Remove the judgment and re-judge by rules">{current.status === 'human' ? 'Revert to automatic' : 'Re-judge by rules'}</button>}
      </div>
    </div>
  );
}
