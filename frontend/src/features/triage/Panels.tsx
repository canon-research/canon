import { useEffect, useState } from 'react';
import { AiMetaTag, Empty, useAction, useLoad } from '../ui';
import { ErrorNote, useDemo } from '../../common';
import { Collection, CollectionDetail, Job, Options, Run, triageApi, Watch } from './api';
import { ago, SCHEDULES } from './util';

/** Judge the ranked papers against a research question and (optionally) park the relevant ones. */
export function ResearchPanel({ run, options, onRun }: { run: Run; options: Options | null; onRun: (r: Run) => void }) {
  const demo = useDemo();
  const [open, setOpen] = useState(!!run.relevance);
  const [question, setQuestion] = useState(run.relevance?.question || '');
  const [judge, setJudge] = useState(false);
  const [top, setTop] = useState(20);
  const [budget, setBudget] = useState(0.5);
  const [threshold, setThreshold] = useState(0.2);
  const [park, setPark] = useState('');   // '' = don't park, 'new' = new collection, else collection id
  const [parkName, setParkName] = useState('');
  const { busy, err, run: act } = useAction();
  useEffect(() => { setQuestion(run.relevance?.question || ''); }, [run.id, run.relevance?.question]);
  const rel = run.relevance;
  const go = () => act('rank', async () => {
    const r = await triageApi.relevance(run.id, {
      question, judge, judge_top: top, budget_usd: budget, threshold,
      park_collection_id: park && park !== 'new' ? Number(park) : null, park_name: park === 'new' ? parkName || 'Relevant papers' : null,
    });
    onRun(r);
  });
  return (
    <div className="panel tri-research">
      <div className="row" style={{ alignItems: 'center', cursor: 'pointer' }} onClick={() => setOpen(!open)}>
        <h3 style={{ margin: 0 }}>Research triage</h3>
        <span className="muted small">{open ? '▾' : '▸'} judge the ranked papers against your research question and park the relevant ones</span>
        <span className="spacer" />
        {rel && <span className="small muted">{rel.relevant} relevant of {rel.scored} scored</span>}
      </div>
      {open && (
        <div style={{ marginTop: 10 }}>
          <ErrorNote e={err} />
          <textarea className="tri-question" rows={2} placeholder="Your research question, for example: How did states use credit to shape land markets?" value={question}
            disabled={demo} onChange={(e) => setQuestion(e.target.value)} />
          {!demo && (
            <div className="row-inline" style={{ margin: '8px 0' }}>
              <label className="small"><input type="checkbox" checked={judge} onChange={(e) => setJudge(e.target.checked)} /> Also have an AI model judge the best</label>
              <input type="number" min={1} max={100} value={top} disabled={!judge} style={{ width: 56 }} onChange={(e) => setTop(Number(e.target.value))} />
              <span className="small muted">papers, spending at most $</span>
              <input type="number" min={0} step={0.1} value={budget} disabled={!judge} style={{ width: 64 }} onChange={(e) => setBudget(Number(e.target.value))} />
              <span className="small muted">Without AI, a paper is relevant when its text similarity is at least</span>
              <input type="number" min={0} max={1} step={0.05} value={threshold} style={{ width: 64 }} onChange={(e) => setThreshold(Number(e.target.value))} />
            </div>
          )}
          {!demo && (
            <div className="row-inline" style={{ margin: '8px 0' }}>
              <span className="small muted">Auto-park relevant papers in</span>
              <select value={park} onChange={(e) => setPark(e.target.value)}>
                <option value="">(don't park)</option>
                {(options?.collections || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                <option value="new">a new collection…</option>
              </select>
              {park === 'new' && <input placeholder="Collection name" value={parkName} onChange={(e) => setParkName(e.target.value)} />}
              <span className="spacer" />
              <button className="btn primary" disabled={!question.trim() || !!busy} onClick={go}>{busy ? 'Scoring…' : 'Score and re-rank'}</button>
            </div>
          )}
          {rel && (
            <div className="small">
              <AiMetaTag meta={rel.ai} /> {rel.scored} papers scored against the question{rel.judged ? `, ${rel.judged} judged` : ''}; {rel.relevant} counted as relevant.
              {rel.ai.note && <span className="muted"> {rel.ai.note}.</span>} Sort the list by Relev. to read them in order.
            </div>
          )}
          {run.parked && (
            <div className="small" style={{ marginTop: 6 }}>
              {run.parked.proposal_id
                ? <>Proposed parking {run.parked.count} papers in <b>{run.parked.collection}</b>: {run.parked.status === 'pending' ? <>waiting for your approval in the <a href="#/queue" className="lnk">review queue</a>.</> : <>{run.parked.status.replace('_', ' ')}.</>}</>
                : <>No paper was relevant, so nothing was parked.</>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function CollectionsPanel({ options, reloadOptions }: { options: Options | null; reloadOptions: () => void }) {
  const demo = useDemo();
  const [sel, setSel] = useState<number | null>(null);
  const [detail, setDetail] = useState<CollectionDetail | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const cols = options?.collections || [];
  const load = (id: number) => triageApi.collection(id).then(setDetail).catch(setErr);
  useEffect(() => { if (sel != null) load(sel); else setDetail(null); }, [sel, cols.length]);
  return (
    <div className="panel">
      <h3>Collections <span className="muted small">named sets of papers; a collection can also be compared like a thinker (a topic)</span></h3>
      <ErrorNote e={err} />
      {cols.length === 0 && <div className="muted">No collections yet. Tick papers in the list and choose Save to collection.</div>}
      <div className="chiprow">
        {cols.map((c) => <button key={c.id} className={'chip' + (sel === c.id ? ' on' : '')} onClick={() => setSel(sel === c.id ? null : c.id)}>{c.name}<span className="n">{c.papers}</span></button>)}
      </div>
      {detail && (
        <div style={{ marginTop: 8 }}>
          {detail.items.length === 0 && <div className="muted small">This collection is empty.</div>}
          {detail.items.map((i) => (
            <div key={i.ref} className="tri-item">
              <span className="spacer">{i.title} <span className="muted small">{i.authors.slice(0, 2).join('; ')}{i.year ? ` · ${i.year}` : ''}{i.in_db ? ' · held' : ' · external'}</span></span>
              {!demo && <button className="btn sm" onClick={() => triageApi.removeFromCollection(detail.id, i.ref).then(setDetail).then(reloadOptions).catch(setErr)}>Remove</button>}
            </div>
          ))}
          {!demo && <button className="btn sm no" style={{ marginTop: 8 }} onClick={() => { if (window.confirm(`Delete the collection "${detail.name}"?`)) triageApi.deleteCollection(detail.id).then(() => { setSel(null); reloadOptions(); }).catch(setErr); }}>Delete collection</button>}
        </div>
      )}
    </div>
  );
}

export function SaveToCollection({ options, refs, onSaved }: { options: Options | null; refs: string[]; onSaved: () => void }) {
  const [msg, setMsg] = useState('');
  if (!refs.length) return null;
  const save = async (v: string) => {
    if (!v) return;
    try {
      if (v === 'new') {
        const name = window.prompt('Name the new collection');
        if (!name) return;
        const c = await triageApi.createCollection(name, refs);
        setMsg(`Saved ${c.papers} papers to ${c.name}`);
      } else {
        const c = await triageApi.addToCollection(Number(v), refs);
        setMsg(`Added ${c.added} new paper${c.added === 1 ? '' : 's'} to ${c.name}`);
      }
      onSaved();
    } catch (e) { setMsg(e instanceof Error ? e.message : String(e)); }
  };
  return (
    <span className="row-inline">
      <select value="" onChange={(e) => save(e.target.value)} title="Save the ticked papers, or every paper in this view when none are ticked">
        <option value="">Save to collection ({refs.length})…</option>
        {(options?.collections || []).map((c: Collection) => <option key={c.id} value={c.id}>{c.name}</option>)}
        <option value="new">New collection…</option>
      </select>
      {msg && <span className="small muted">{msg}</span>}
    </span>
  );
}

const STATUS: Record<string, string> = { queued: 'queued', running: 'running', done: 'done', failed: 'failed', cancelled: 'cancelled' };

export function JobPill({ job, onCancel }: { job: Job; onCancel?: () => void }) {
  const pct = job.total ? Math.round((100 * job.progress) / job.total) : 0;
  return (
    <span className="row-inline">
      <span className={'tag st ' + (job.status === 'done' ? 'applied' : job.status === 'failed' ? 'failed' : job.status === 'running' ? 'pending' : '')}>Harvest citations · {STATUS[job.status] || job.status}</span>
      {job.status === 'running' && <><span className="bar" style={{ width: 110 }}><i style={{ width: `${pct}%`, background: 'var(--accent)' }} /></span><span className="small muted">{job.progress}/{job.total} works</span></>}
      {job.status === 'running' && <span className="small muted">{job.step}</span>}
      {job.status === 'done' && <span className="small muted">{job.works_found} works found, {job.papers_added} new papers, {job.citations_added} new citation links</span>}
      {job.error && <span className="small red-t">{job.error}</span>}
      {onCancel && (job.status === 'queued' || job.status === 'running') && <button className="btn sm" onClick={onCancel}>Cancel</button>}
    </span>
  );
}

export function WatchRow({ w, reload, compact }: { w: Watch; reload: () => void; compact?: boolean }) {
  const demo = useDemo();
  const { busy, err, run } = useAction();
  const [note, setNote] = useState('');
  return (
    <div className="tri-watch">
      <ErrorNote e={err} />
      <div className="row-inline">
        <b>{w.name}</b>
        {w.new_count > 0 && <span className="pill green" title="New papers citing this person since you last marked them seen">+{w.new_count} new</span>}
        {demo ? <span className="tag">{w.schedule}</span> : (
          <select value={w.schedule} onChange={(e) => run('s', () => triageApi.setSchedule(w.id, e.target.value)).then(reload)}>
            {SCHEDULES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        )}
        <span className="small muted">{w.last_checked ? `checked ${ago(w.last_checked)}` : 'never checked'}{w.due && w.last_checked ? ' · due' : ''}</span>
        {!compact && <span className="spacer" />}
        {!demo && <>
          <button className="btn sm" disabled={!!busy} onClick={() => run('c', async () => { const r = await triageApi.checkWatch(w.id); setNote(r.note || `${r.new} new paper${r.new === 1 ? '' : 's'} found`); }).then(reload)}>{busy === 'c' ? 'Checking…' : 'Check now'}</button>
          {w.new_count > 0 && <button className="btn sm" onClick={() => run('m', () => triageApi.seen(w.id)).then(reload)}>Mark seen</button>}
          <button className="btn sm no" onClick={() => run('u', () => triageApi.unwatch(w.id)).then(reload)}>Stop watching</button>
        </>}
      </div>
      {(note || w.last_error) && <div className="small muted">{note || w.last_error}</div>}
    </div>
  );
}

/** Every citation watch of the project, plus the harvest job queue. */
export function WatchesPanel() {
  const { data: watches, reload } = useLoad(() => triageApi.watches(), []);
  const { data: jobs, reload: reloadJobs } = useLoad(() => triageApi.jobs(), []);
  const demo = useDemo();
  const active = (jobs || []).some((j) => j.status === 'queued' || j.status === 'running');
  useEffect(() => {
    if (demo || !active) return;
    const t = setInterval(reloadJobs, 2500);
    return () => clearInterval(t);
  }, [active, demo, reloadJobs]);
  return (
    <div className="panel">
      <h3>Citation watches <span className="muted small">new papers citing a person's works, checked on a schedule</span></h3>
      {watches && watches.length === 0 && <div className="muted small">No watches yet. Open a thinker's Coverage tab to watch them.</div>}
      {(watches || []).map((w) => <WatchRow key={w.id} w={w} reload={reload} />)}
      {jobs && jobs.length > 0 && (
        <>
          <hr />
          <h4>Harvest queue</h4>
          {jobs.slice(0, 8).map((j) => (
            <div key={j.id} className="tri-watch row-inline"><b>{j.person}</b><JobPill job={j} onCancel={() => triageApi.cancelJob(j.id).then(reloadJobs)} /><span className="small muted">{ago(j.created_at)}</span></div>
          ))}
        </>
      )}
    </div>
  );
}

export { Empty };
