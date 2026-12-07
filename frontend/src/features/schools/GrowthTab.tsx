import { useMemo, useState } from 'react';
import { ErrorNote } from '../../common';
import { useLoad } from '../ui';
import { schoolsApi } from './api';
import { Bars, day, Steps } from './shared';
import type { TabProps } from './SchoolPage';

const KIND: Record<string, string> = { school_created: 'School created', renamed: 'Renamed', member_added: 'Member added', member_removed: 'Member removed', edge_added: 'Sub-school linked', edge_removed: 'Link removed' };

export default function GrowthTab({ school }: TabProps) {
  const [cone, setCone] = useState(true);
  const { data, err } = useLoad(() => schoolsApi.growth(school.id, cone), [school.id, cone]);
  const [since, setSince] = useState('');
  const snap = useMemo(() => {
    if (!data || !since) return null;
    const end = since + 'T23:59:59';
    const at = new Set<number>(), nowSet = new Set(data.current_members.map((m) => m.person_id));
    const names = new Map<number, string>();
    data.events.forEach((e) => {
      if (!e.person_id) return;
      names.set(e.person_id, e.person || String(e.person_id));
      if (e.at.slice(0, 19) > end) return;
      if (e.kind === 'member_added') at.add(e.person_id); else if (e.kind === 'member_removed') at.delete(e.person_id);
    });
    data.current_members.forEach((m) => names.set(m.person_id, m.name));
    const nm = (p: number) => names.get(p) || String(p);
    return { then: at.size, now: nowSet.size, added: [...nowSet].filter((p) => !at.has(p)).map(nm), removed: [...at].filter((p) => !nowSet.has(p)).map(nm) };
  }, [data, since]);
  const steps = (data?.members_over_time || []).map((p) => ({ t: Date.parse(p.at), v: p.members }));
  return (
    <>
      <ErrorNote e={err} />
      <div className="row-inline"><span className="muted">Direct members over time come from this school's change history; citations are counted in the held corpus by year of the citing text.</span><span className="spacer" />
        <label className="inline"><input type="checkbox" checked={cone} onChange={(e) => setCone(e.target.checked)} /> Include sub-schools in citation counts</label></div>
      <div className="two-col">
        <div className="panel"><h3>Direct members over time <span className="muted small">(count of people)</span></h3><Steps pts={steps} unit="members" /></div>
        <div className="panel"><h3>Citations to the school per year <span className="muted small">(events in held texts)</span></h3>
          {data && data.citations_by_year.length ? <Bars data={data.citations_by_year.map((y) => ({ label: String(y.year), value: y.events }))} unit="citation events" /> : <div className="muted">No held text cites this school's members yet.</div>}</div>
      </div>
      {data && data.member_years.length > 0 && (
        <div className="panel"><h3>Most-cited members by year of the citing text <span className="muted small">(events)</span></h3>
          <table className="table sch-table"><thead><tr><th>Member</th>{data.citations_by_year.map((y) => <th key={y.year} className="num">{y.year}</th>)}</tr></thead>
            <tbody>{data.member_years.map((m) => <tr key={m.person_id} className="static"><td>{m.name}</td>{m.series.map((s) => <td key={s.year} className="num">{s.events || ''}</td>)}</tr>)}</tbody></table></div>)}
      <div className="panel">
        <h3>Compare membership now with an earlier date</h3>
        <div className="row-inline">Snapshot date <input type="date" value={since} onChange={(e) => setSince(e.target.value)} style={{ width: 160 }} /></div>
        {snap && <p>{snap.then} members then, {snap.now} now. <b>Added since:</b> {snap.added.join(', ') || 'nobody'}. <b>Removed since:</b> {snap.removed.join(', ') || 'nobody'}.</p>}
      </div>
      <div className="panel"><h3>Change history</h3>
        <table className="table sch-table"><thead><tr><th>Date</th><th>Change</th><th>By</th></tr></thead>
          <tbody>{[...(data?.events || [])].reverse().map((e, i) => <tr key={i} className="static"><td>{day(e.at)}</td><td>{KIND[e.kind] || e.kind}: <span className="muted">{e.label}</span></td><td>{e.by === 'ai' ? <span className="ai">AI</span> : 'you'}</td></tr>)}</tbody></table></div>
    </>
  );
}
