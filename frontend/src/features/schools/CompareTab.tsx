import { Fragment, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { Bar, Empty, useLoad } from '../ui';
import { schoolsApi } from './api';
import { Dot } from './shared';
import type { TabProps } from './SchoolPage';

export default function CompareTab({ school }: TabProps) {
  const demo = useDemo();
  const { data: idx } = useLoad(() => schoolsApi.index(), []);
  const [others, setOthers] = useState<number[]>([]);
  const [cone, setCone] = useState(true);
  const [open, setOpen] = useState<number | null>(null);
  const ids = [school.id, ...others];
  const { data, err } = useLoad(() => (others.length ? schoolsApi.compare(ids, cone) : Promise.resolve(null)), [school.id, others.join(','), cone]);
  const toggle = (id: number) => setOthers(demo ? (others[0] === id ? [] : [id]) : others.includes(id) ? others.filter((x) => x !== id) : [...others, id]);
  return (
    <>
      <p className="muted small">Pick one or more other schools. The table lists held texts that cite all of the chosen schools, most evenly balanced first: this is the literature that sits between them.</p>
      <div className="sch-pick">{(idx?.schools || []).filter((s) => s.id !== school.id).map((s) => (
        <label key={s.id} className="inline"><input type={demo ? 'radio' : 'checkbox'} checked={others.includes(s.id)} onChange={() => toggle(s.id)} /><Dot color={s.color} />{s.name}</label>))}
        <span className="spacer" /><label className="inline"><input type="checkbox" checked={cone} onChange={(e) => setCone(e.target.checked)} /> Include sub-schools</label></div>
      <ErrorNote e={err} />
      {!others.length && <Empty title="Choose a school to compare with">{demo ? 'The demo compares two schools at a time.' : 'Choose one or more.'}</Empty>}
      {data && <>
        <p className="muted small">{data.note} {data.shared_members.length > 0 && <>Members in both: {data.shared_members.map((m) => m.name).join(', ')}.</>}</p>
        <table className="table sch-table">
          <thead><tr><th>Held text citing every chosen school</th><th>By</th><th className="num">Year</th><th className="num" title="Fewest citations to a school ÷ most, within this text. 100% = cited equally.">Balance</th>
            {data.schools.map((s) => <th key={s.id} className="num" title="Citation events"><Dot color={s.color} />{s.name}</th>)}</tr></thead>
          <tbody>
            {data.rows.map((r) => (
              <Fragment key={r.work_id}>
                <tr onClick={() => setOpen(open === r.work_id ? null : r.work_id)}>
                  <td><span className="caret">{open === r.work_id ? '▾' : '▸'}</span> {r.title}</td><td>{r.thinker}</td><td className="num">{r.year ?? ''}</td>
                  <td className="num"><span className="sch-bal"><Bar value={r.balance} max={100} color={r.balance >= 60 ? 'var(--green)' : r.balance >= 30 ? 'var(--amber)' : 'var(--red)'} />{r.balance.toFixed(0)}%</span></td>
                  {r.schools.map((c) => <td key={c.school_id} className="num">{c.events}</td>)}
                </tr>
                {open === r.work_id && <tr className="static"><td colSpan={4 + data.schools.length}>
                  <div className="sch-cards">{r.schools.map((c, i) => (
                    <div key={c.school_id} className="sc" style={{ borderTopColor: data.schools[i].color }}>
                      <h4>{c.name}</h4><div className="muted small">{c.events} events · {c.members_cited} members cited (of {data.schools[i].members} people in the school)</div>
                      <ul>{c.people.map((p) => <li key={p.person_id}><b>{p.name}</b> × {p.events}
                        <div className="muted small">{p.works.map((w) => `${w.title}${w.year ? ` (${w.year})` : ''} × ${w.events}`).join('; ')}</div></li>)}</ul>
                    </div>))}</div>
                </td></tr>}
              </Fragment>))}
            {!data.rows.length && <tr className="static"><td colSpan={4 + data.schools.length} className="muted">No held text cites members of every chosen school.</td></tr>}
          </tbody>
        </table></>}
    </>
  );
}
