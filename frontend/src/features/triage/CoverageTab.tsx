import { useEffect, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import type { ThinkerTabProps } from '../registry';
import { useAction, useLoad } from '../ui';
import { triageApi } from './api';
import { JobPill, WatchRow } from './Panels';
import { ago, SCHEDULES } from './util';
import './triage.css';

/** Thinker tab: what is held versus what is known, the harvest job, and the citation watch. */
export default function CoverageTab({ thinkerId }: ThinkerTabProps) {
  const demo = useDemo();
  const { data, err, reload } = useLoad(() => triageApi.coverage(thinkerId), [thinkerId]);
  const { busy, err: aerr, run } = useAction();
  const [sched, setSched] = useState('monthly');
  const job = data?.jobs[0];
  const active = !!job && (job.status === 'queued' || job.status === 'running');
  useEffect(() => {
    if (demo || !active) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [active, demo, reload]);
  if (!data) return <ErrorNote e={err} />;
  const c = data.coverage;
  const pct = (a: number, b: number) => (b ? Math.round((100 * a) / b) : 0);
  return (
    <div>
      <ErrorNote e={err || aerr} />
      <div className="panel">
        <div className="tri-cov">
          <div><div className="tri-big sm">{c.works_harvested}/{c.known_works}<span> known works with citing papers harvested {c.known_works ? `(${pct(c.works_harvested, c.known_works)}%)` : ''}</span></div></div>
          <div><div className="tri-big sm">{c.citations_harvested.toLocaleString()}{c.citations_expected ? `/${c.citations_expected.toLocaleString()}` : ''}<span> citations harvested{c.citations_expected ? ` of about ${c.citations_expected.toLocaleString()} reported (${pct(c.citations_harvested, c.citations_expected)}%)` : ''}</span></div></div>
          <div><div className="tri-big sm">{c.known_held}/{c.known_works}<span> known works held as full text; {c.held_texts} texts held in total</span></div></div>
        </div>
        <div className="small muted" style={{ marginTop: 6 }}>
          Held means the full text is in your corpus. Known means the work and its citing papers are in your local citation graph, harvested from OpenAlex{c.openalex_id ? ` (author ${c.openalex_id})` : ''}. Last harvested: {c.last_harvested ? ago(c.last_harvested) : 'never'}.
        </div>
        <div className="row-inline" style={{ marginTop: 10 }}>
          {job && <JobPill job={job} onCancel={() => run('x', () => triageApi.cancelJob(job.id)).then(reload)} />}
          <span className="spacer" />
          {!demo && <button className="btn primary" disabled={!data.can_harvest || active || !!busy} onClick={() => run('h', () => triageApi.harvest(thinkerId)).then(reload)}>{c.known_works ? 'Harvest citations again' : 'Harvest citations'}</button>}
        </div>
      </div>

      <div className="panel">
        <h3>Citation watch</h3>
        {data.watch ? <WatchRow w={data.watch} reload={reload} /> : (
          <div className="row-inline">
            <span className="muted">Not watched. A watch looks for new papers citing this thinker's works and counts them here.</span>
            {!demo && <>
              <select value={sched} onChange={(e) => setSched(e.target.value)}>{SCHEDULES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
              <button className="btn" disabled={!!busy} onClick={() => run('w', () => triageApi.watch('thinker', thinkerId, sched)).then(reload)}>Watch</button></>}
          </div>
        )}
      </div>

      <div className="panel">
        <h3>Known works <span className="muted small">{data.works.length} from the citation graph, most cited first</span></h3>
        {data.works.length === 0 && <div className="muted">Nothing harvested yet. {demo ? 'The read-only demo does not contact outside services.' : 'Harvest citations to list this thinker\'s works and the papers citing them.'}</div>}
        {data.works.length > 0 && (
          <table className="table">
            <thead><tr><th>Title</th><th className="num">Yr</th><th className="num" title="Citations reported by OpenAlex">Cited by</th><th className="num" title="Citing papers stored locally">Papers held locally</th><th>Status</th></tr></thead>
            <tbody>{data.works.slice(0, 100).map((w) => (
              <tr key={w.id}><td>{w.title}</td><td className="num">{w.year ?? ''}</td><td className="num">{w.cited_by_count.toLocaleString()}</td><td className="num">{w.citing_papers}</td>
                <td>{w.held ? <span className="pill green">held</span> : <span className="muted small">known only</span>}{w.harvested ? '' : <span className="muted small"> · citations not harvested</span>}</td></tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}
