import { useState } from 'react';
import { ErrorNote, useDemo } from '../common';
import { projectsApi, Proposal } from './projectsApi';
import { useProject } from './project';
import { Empty, useAction, useLoad } from './ui';

const STATUS_LABEL: Record<string, string> = {
  pending: 'awaiting approval', applied: 'approved', auto_applied: 'auto-applied', rejected: 'rejected', undone: 'undone', failed: 'failed',
};

export default function QueuePage() {
  const demo = useDemo();
  const { project, refresh } = useProject();
  const [filter, setFilter] = useState('pending');
  const { data, err, reload } = useLoad(() => projectsApi.queue(filter === 'all' ? undefined : filter), [filter]);
  const { busy, err: aerr, run } = useAction();
  const act = async (fn: () => Promise<unknown>) => { await run('x', fn); reload(); };
  const groups = new Map<string, Proposal[]>();
  (data?.items || []).forEach((p) => { const g = p.group || p.label; groups.set(g, [...(groups.get(g) || []), p]); });
  const counts = data?.counts || {};

  return (
    <div className="page">
      <div className="eyebrow">Review queue</div>
      <h1>AI proposals</h1>
      <p className="muted">Every change an AI step wants to make (school members, engagement labels, relations, cohort members…) waits here for your click. Turn Autopilot on to let them apply at once; they stay listed so you can undo any of them.</p>
      <ErrorNote e={err || aerr} />
      {project && (
        <div className="panel slim row" style={{ alignItems: 'center' }}>
          <button className={'switch' + (project.autopilot ? ' on' : '')} disabled={demo || !!busy}
            onClick={() => act(async () => { await projectsApi.patch(project.id, { autopilot: !project.autopilot }); await refresh(); })}><i /></button>
          <b>Autopilot {project.autopilot ? 'ON' : 'OFF'}</b>
          <span className="muted">{project.autopilot ? 'AI changes apply immediately; undo any of them below.' : 'Standing authority is off: every proposed change queues for your click.'}</span>
          <span className="spacer" />
          <span className="muted">{counts.pending || 0} awaiting · {(counts.applied || 0) + (counts.auto_applied || 0)} applied · {counts.auto_applied || 0} auto-applied</span>
        </div>
      )}
      <div className="chiprow tight">
        {['pending', 'auto_applied', 'applied', 'rejected', 'undone', 'all'].map((s) => (
          <button key={s} className={'chip' + (filter === s ? ' on' : '')} onClick={() => setFilter(s)}>{s === 'all' ? 'all' : STATUS_LABEL[s]}{s !== 'all' && <span className="n">{counts[s] || 0}</span>}</button>
        ))}
      </div>
      {data && data.items.length === 0 && <Empty title="Nothing here">AI suggestions from schools, engagement, cohorts and triage will appear here.</Empty>}
      {[...groups.entries()].map(([g, items]) => (
        <div key={g} className="panel">
          <div className="row" style={{ alignItems: 'center' }}>
            <h3 style={{ margin: 0 }}>{g}</h3><span className="muted">{items.length}</span><span className="spacer" />
            {!demo && filter === 'pending' && items[0]?.group && <>
              <button className="btn sm ok" onClick={() => act(() => projectsApi.bulk('approve', items[0].group))}>Approve all</button>
              <button className="btn sm no" onClick={() => act(() => projectsApi.bulk('reject', items[0].group))}>Reject all</button>
            </>}
          </div>
          {items.map((p) => (
            <div key={p.id} className="proposal">
              <div className="row" style={{ alignItems: 'baseline' }}>
                <span className="spacer"><b>{p.summary}</b></span>
                <span className={'tag st ' + p.status}>{STATUS_LABEL[p.status] || p.status}</span>
                <span className="muted small">{p.source || 'rule-based'}</span>
              </div>
              {p.detail && <div className="muted small">{p.detail}</div>}
              {p.error && <div className="red-t small">{p.error}</div>}
              {!demo && (
                <div className="actions" style={{ marginTop: 4 }}>
                  {(p.status === 'pending' || p.status === 'failed') && <>
                    <button className="btn sm ok" onClick={() => act(() => projectsApi.decide(p.id, 'approve'))}>Approve</button>
                    <button className="btn sm no" onClick={() => act(() => projectsApi.decide(p.id, 'reject'))}>Reject</button>
                  </>}
                  {p.undoable && <button className="btn sm" onClick={() => act(() => projectsApi.decide(p.id, 'undo'))}>Undo</button>}
                </div>
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
