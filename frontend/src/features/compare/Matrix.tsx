import { useState } from 'react';
import type { Comparison } from './types';

export function JaccardMatrix({ cmp, names }: { cmp: Comparison; names: string[] }) {
  const [what, setWhat] = useState<'persons' | 'works'>('persons');
  const m = cmp.jaccard[what];
  const max = Math.max(0.0001, ...m.flatMap((r, i) => r.filter((_, j) => i !== j)));
  return (
    <div className="panel">
      <div className="mhead">
        <h3>Jaccard overlap</h3>
        <div className="seg">
          <button className={what === 'persons' ? 'on' : ''} onClick={() => setWhat('persons')}>people cited</button>
          <button className={what === 'works' ? 'on' : ''} onClick={() => setWhat('works')}>works cited</button>
        </div>
      </div>
      <p className="muted small">Shared ÷ combined: of everything either thinker cites, the share that both cite. 0% = nothing in common, 100% = identical {what === 'persons' ? 'people' : 'works'}.</p>
      <table className="heat">
        <thead><tr><th />{names.map((n) => <th key={n}>{n}</th>)}</tr></thead>
        <tbody>
          {m.map((row, i) => (
            <tr key={i}>
              <th>{names[i]}</th>
              {row.map((v, j) => (
                <td key={j} className={i === j ? 'diag' : ''} style={i === j ? undefined : { background: `rgba(110,168,254,${0.08 + 0.7 * (v / max)})` }} title={i === j ? '' : `${names[i]} and ${names[j]}: ${(v * 100).toFixed(1)}%`}>
                  {i === j ? '—' : `${(v * 100).toFixed(1)}%`}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Intersections({ cmp, names }: { cmp: Comparison; names: string[] }) {
  const idx = new Map(cmp.ids.map((id, i) => [id, i]));
  const max = Math.max(1, ...cmp.intersections.map((x) => x.size));
  const rows = cmp.intersections.slice(0, 16);
  return (
    <div className="panel">
      <h3>Who cites whom: every combination</h3>
      <p className="muted small">Each bar counts the people cited by exactly that combination of thinkers (and by none of the others). Filled dots show the combination.</p>
      <div className="upset">
        <div className="upset-head"><span /><span className="dots">{names.map((n) => <span key={n} title={n}>{n.slice(0, 3)}</span>)}</span><span /></div>
        {rows.map((x, k) => (
          <div className="upset-row" key={k} title={x.examples.join('; ')}>
            <span className="bar"><i style={{ width: `${(x.size / max) * 100}%` }} /></span>
            <span className="dots">{names.map((_, i) => <span key={i} className={x.members.some((id) => idx.get(id) === i) ? 'on' : ''} />)}</span>
            <span className="lab"><b>{x.size}</b> {x.members.length === 1 ? `only ${names[idx.get(x.members[0]) ?? 0]}` : x.members.length === names.length ? 'all of them' : x.members.map((id) => names[idx.get(id) ?? 0]).join(' + ')}
              <span className="muted"> · {x.examples.slice(0, 3).map((e) => e.split(',')[0]).join(', ')}</span></span>
          </div>
        ))}
      </div>
    </div>
  );
}
