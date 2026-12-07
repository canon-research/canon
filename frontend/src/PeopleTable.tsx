import { useMemo, useState } from 'react';
import type { UPerson, Universe } from './types';
import { LOCATIONS, FORMS } from './types';
import { AiTag, yearsLabel } from './common';
import { DepthBadge, RelationTags, usePeopleMap } from './features/engagement/depth';

type Key = 'name' | 'events' | 'texts' | 'works_cited' | 'first_year' | 'importance' | 'depth';

export const LOC_COLOR: Record<string, string> = { in_text: '#7aa2d6', footnote: '#c79a6b', endnote: '#7fb08a', reference_list: '#a68cc7' };
const ABBR: Record<string, string> = { in_text: 'text', footnote: 'fn', endnote: 'en', reference_list: 'ref', explicit: 'expl', parenthetical: 'par', not_named: 'n/n' };

function Mini({ keys, counts, colored }: { keys: string[]; counts: Record<string, number>; colored?: boolean }) {
  return (
    <span className="mini">
      {keys.filter((k) => counts[k]).map((k) => (
        <span key={k}>{colored && <i style={{ background: LOC_COLOR[k] }} />}{ABBR[k]} {counts[k]}</span>
      ))}
    </span>
  );
}

export default function PeopleTable({ data, onSelect }: { data: Universe | null; onSelect: (id: number) => void }) {
  const [key, setKey] = useState<Key>('events');
  const [dir, setDir] = useState(-1);
  const eng = usePeopleMap(data?.thinker.id);
  const rows = useMemo(() => {
    const r = [...(data?.persons || [])];
    const val = (p: UPerson): string | number | null => {
      const e = eng?.people[String(p.id)];
      if (key === 'importance') return e?.importance ?? 0;
      if (key === 'depth') return (e?.weight ?? 0) * 1e6 + (e?.importance ?? 0);
      return p[key] ?? 0;
    };
    r.sort((a: UPerson, b: UPerson) => {
      const x = val(a) ?? 0, y = val(b) ?? 0;
      return (typeof x === 'string' ? x.localeCompare(y as string) : (x as number) - (y as number)) * dir;
    });
    return r;
  }, [data, key, dir, eng]);
  const th = (k: Key, label: React.ReactNode, num = true) => (
    <th className={num ? 'num' : ''} onClick={() => { if (key === k) setDir(-dir); else { setKey(k); setDir(k === 'name' ? 1 : -1); } }}>
      {label}{key === k ? (dir > 0 ? ' ▲' : ' ▼') : ''}
    </th>
  );
  if (!data) return <p className="muted">Loading…</p>;
  return (
    <>
      <p className="muted note">
        {data.totals.shown} of {data.totals.persons.toLocaleString()} persons under these settings ·{' '}
        {eng && eng.assessed > 0 ? <>depth of engagement and how cited come from the project's "{eng.schema.name}" schema (hover a badge for the rationale)</> : 'engagement not assessed yet: run the classifier on the Engagement tab'}.
        {' '}<label className="inline">Rank by <select value={key === 'importance' ? 'importance' : 'events'} onChange={(e) => { setKey(e.target.value as Key); setDir(-1); }}>
          <option value="events">Events</option><option value="importance">Engagement importance (depth weight × events)</option></select></label>
      </p>
      <table className="table">
        <thead><tr>{th('name', 'Person', false)}{th('depth', <>Depth of engagement <AiTag title="Rule-based, AI or human judgment of how deeply the thinker engages this person (deepest of any one work)." /></>, false)}<th>How cited</th>{th('events', <>Events <AiTag /></>)}{th('texts', 'In texts')}{th('works_cited', 'Works cited')}{th('first_year', 'First–last')}<th>Where</th><th>Form</th></tr></thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.id} onClick={() => onSelect(p.id)}>
              <td>{p.name}</td>
              <td>{(() => { const e = eng?.people[String(p.id)]; return <DepthBadge schema={eng?.schema} depth={e?.depth ?? 'not_assessed'} label={e?.depth_label} info={e} method={e?.method} status={e?.status} model={e?.model} />; })()}</td>
              <td><RelationTags relations={Object.entries(eng?.people[String(p.id)]?.relations || {}).map(([name, count]) => ({ name, count }))} /></td>
              <td className="num">{p.events}</td><td className="num">{p.texts}</td><td className="num">{p.works_cited}</td>
              <td className="num">{yearsLabel(p.first_year, p.last_year)}</td>
              <td><Mini keys={LOCATIONS} counts={p.locations} colored /></td><td><Mini keys={FORMS} counts={p.forms} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
