import { ErrorNote } from '../../common';
import { Bar, Empty, useLoad } from '../ui';
import type { ThinkerTabProps } from '../registry';
import { schoolsApi } from './api';
import { Dot, pct } from './shared';

/** "Compare with all schools": how much this thinker cites each school. */
export default function ThinkerSchoolsTab({ thinkerId }: ThinkerTabProps) {
  const { data, err } = useLoad(() => schoolsApi.thinker(thinkerId), [thinkerId]);
  if (data && !data.rows.length) return <Empty title="No schools in this project yet">Build schools on the <a href="#/schools">Schools</a> page to see how this thinker engages with them.</Empty>;
  const max = Math.max(1, ...(data?.rows.map((r) => r.events) || [1]));
  return (
    <>
      <ErrorNote e={err} />
      {data && <p className="muted">
        Compare with all schools: {data.thinker.name} has {data.total_events} person-resolved citation events across {data.texts} held texts. {data.note}</p>}
      <table className="table sch-table">
        <thead><tr><th>School (with sub-schools)</th><th className="num" title="Citation events by this thinker citing a member of the school">Events</th><th className="num" title="Distinct members cited, of all members">Members cited</th><th className="num">Texts citing</th><th className="num">Share of their citations</th><th>Most cited members</th></tr></thead>
        <tbody>{(data?.rows || []).map((r) => (
          <tr key={r.school_id} onClick={() => { window.location.hash = `#/schools/${r.school_id}`; }}>
            <td><Dot color={r.color} /><a href={`#/schools/${r.school_id}`}>{r.name}</a></td>
            <td className="num"><Bar value={r.events} max={max} color={r.color} /> {r.events}</td>
            <td className="num">{r.members_cited} of {r.members}</td><td className="num">{r.texts_citing}</td><td className="num">{pct(r.share)}</td>
            <td className="muted">{r.top.map((t) => `${t.name} × ${t.events}`).join(', ')}</td>
          </tr>))}</tbody>
      </table>
    </>
  );
}
