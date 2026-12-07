import { Fragment, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { Bar, Empty, useAction, useLoad } from '../ui';
import { schoolsApi } from './api';
import { pct } from './shared';
import type { TabProps } from './SchoolPage';

type Sub = 'papers' | 'authors' | 'cross' | 'lists';
const SUBS: [Sub, string][] = [['papers', 'Citing papers'], ['authors', 'Citing authors'], ['cross', 'Cross-entity'], ['lists', 'Saved lists']];

export default function CitationsTab(props: TabProps) {
  const { school } = props;
  const [sub, setSub] = useState<Sub>('papers');
  const [cone, setCone] = useState(true);
  const { data, err } = useLoad(() => schoolsApi.citations(school.id, cone), [school.id, cone]);
  return (
    <>
      <div className="row-inline">
        <div className="sch-sub" style={{ flex: 1 }}>{SUBS.map(([k, l]) => <button key={k} className={sub === k ? 'active' : ''} onClick={() => setSub(k)}>{l}</button>)}</div>
        <label className="inline"><input type="checkbox" checked={cone} onChange={(e) => setCone(e.target.checked)} /> Include sub-schools (cone)</label>
      </div>
      <ErrorNote e={err} />
      {data && data.members.length === 0 && <Empty title="This school has no members yet">Add members on the Members tab to see who cites them.</Empty>}
      {data && data.members.length > 0 && <p className="muted small">
        {data.total_events} citation events by {data.authors.length} thinker(s) in {data.papers.length} held text(s) cite the {data.members.length} people in this {cone ? 'cone' : 'school'}. Self-citations and rejected events are left out.</p>}
      {data && sub === 'papers' && <Papers data={data} schoolId={school.id} openReader={props.openReader} />}
      {data && sub === 'authors' && <Authors data={data} schoolId={school.id} />}
      {sub === 'cross' && <CrossEntity schoolId={school.id} />}
      {sub === 'lists' && <Lists schoolId={school.id} />}
    </>
  );
}

type Data = NonNullable<ReturnType<typeof useLoad<Awaited<ReturnType<typeof schoolsApi.citations>>>>['data']>;

function Papers({ data, schoolId, openReader }: { data: Data; schoolId: number; openReader: TabProps['openReader'] }) {
  const demo = useDemo();
  const [open, setOpen] = useState<number | null>(null);
  const [sel, setSel] = useState<number[]>([]);
  const { err, run } = useAction();
  const [saved, setSaved] = useState('');
  const maxE = Math.max(1, ...data.papers.map((p) => p.events));
  const save = async () => {
    const name = window.prompt('Name this list of citing papers', `${data.school.name}: citing papers`);
    if (name && await run('save', () => schoolsApi.saveList(schoolId, { name, kind: 'papers', items: sel }))) { setSaved(`Saved “${name}”.`); setSel([]); }
  };
  return (
    <>
      <ErrorNote e={err} />
      {!demo && <div className="row-inline" style={{ marginBottom: 6 }}><button className="btn sm" disabled={!sel.length} onClick={save}>Save {sel.length || ''} selected as a list</button><span className="sch-ok">{saved}</span></div>}
      <table className="table sch-table">
        <thead><tr>{!demo && <th />}<th>Held text that cites the school</th><th>By</th><th className="num">Year</th><th className="num" title="Distinct school members cited in this text">Members cited</th><th className="num" title="Distinct cited works of those members that this text resolves">Works cited</th><th className="num" title="Citation events">Events</th></tr></thead>
        <tbody>
          {data.papers.map((p) => (
            <Fragment key={p.work_id}>
              <tr onClick={() => setOpen(open === p.work_id ? null : p.work_id)}>
                {!demo && <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={sel.includes(p.work_id)} onChange={(e) => setSel(e.target.checked ? [...sel, p.work_id] : sel.filter((x) => x !== p.work_id))} /></td>}
                <td><span className="caret">{open === p.work_id ? '▾' : '▸'}</span> {p.title}</td>
                <td><a href={`#/thinker/${p.thinker_id}`} onClick={(e) => e.stopPropagation()}>{p.thinker}</a></td>
                <td className="num">{p.year ?? ''}</td><td className="num">{p.members_cited}</td><td className="num">{p.works_cited}</td>
                <td className="num"><Bar value={p.events} max={maxE} /> {p.events}</td>
              </tr>
              {open === p.work_id && (
                <tr className="static"><td colSpan={demo ? 6 : 7} className="wrap">
                  {p.members.map((m) => <span key={m.person_id} className="badge">{m.name} × {m.events}</span>)}
                  <button className="link small" onClick={() => openReader({ workId: p.work_id, page: 1 })}>Open the text</button>
                </td></tr>)}
            </Fragment>))}
        </tbody>
      </table>
    </>
  );
}

function Authors({ data, schoolId }: { data: Data; schoolId: number }) {
  const demo = useDemo();
  const { err, run } = useAction();
  const [saved, setSaved] = useState('');
  const max = Math.max(1, ...data.authors.map((a) => a.events));
  const save = async () => {
    const name = window.prompt('Name this list of citing authors', `${data.school.name}: citing authors`);
    if (name && await run('save', () => schoolsApi.saveList(schoolId, { name, kind: 'authors', items: data.authors.map((a) => a.thinker_id) }))) setSaved(`Saved “${name}”.`);
  };
  return (
    <>
      <ErrorNote e={err} />
      {!demo && <div className="row-inline" style={{ marginBottom: 6 }}><button className="btn sm" disabled={!data.authors.length} onClick={save}>Save these authors as a list</button><span className="sch-ok">{saved}</span></div>}
      <table className="table sch-table">
        <thead><tr><th>Held thinker</th><th className="num">Events citing the school</th><th className="num">Texts citing</th><th className="num">Members cited</th><th className="num" title="Events citing the school divided by all of this thinker's person-resolved citation events">Share of their citations</th></tr></thead>
        <tbody>{data.authors.map((a) => (
          <tr key={a.thinker_id} onClick={() => { window.location.hash = `#/thinker/${a.thinker_id}/schools`; }}>
            <td><a href={`#/thinker/${a.thinker_id}`} onClick={(e) => e.stopPropagation()}>{a.name}</a></td>
            <td className="num"><Bar value={a.events} max={max} /> {a.events}</td><td className="num">{a.texts_citing}</td><td className="num">{a.members_cited}</td><td className="num">{pct(a.share)}</td>
          </tr>))}</tbody>
      </table>
      {data.by_year.length > 0 && <p className="muted small">By year of the citing text: {data.by_year.map((y) => `${y.year}: ${y.events}`).join(' · ')} (charted on the Growth tab).</p>}
    </>
  );
}

function CrossEntity({ schoolId }: { schoolId: number }) {
  const { data: idx } = useLoad(() => schoolsApi.index(), []);
  const [other, setOther] = useState<number | undefined>(undefined);
  const { data, err } = useLoad(() => schoolsApi.cross(schoolId, other), [schoolId, other]);
  return (
    <>
      <p className="muted small">Cross-entity analysis follows the members who are thinkers we hold: whom do their own texts cite? Pick a second school to see the people both schools' own texts cite.</p>
      <div className="row-inline"><label className="inline">Compare with <select value={other ?? ''} onChange={(e) => setOther(e.target.value ? Number(e.target.value) : undefined)}>
        <option value="">no other school (what this school's thinkers cite)</option>{(idx?.schools || []).filter((s) => s.id !== schoolId).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label></div>
      <ErrorNote e={err} />
      {data && <p className="muted small">Thinkers held in this school: {data.thinkers.join(', ') || 'none'}{data.other && <> · in {data.other.name}: {(data.other_thinkers || []).join(', ') || 'none'}</>}</p>}
      {data?.cited && <table className="table sch-table"><thead><tr><th>Person cited</th><th className="num">Events</th><th>By</th></tr></thead>
        <tbody>{data.cited.map((c) => <tr key={c.person_id} className="static"><td>{c.name}</td><td className="num">{c.events}</td><td className="muted">{Object.entries(c.by).map(([k, v]) => `${k} × ${v}`).join(', ')}</td></tr>)}
          {!data.cited.length && <tr className="static"><td colSpan={3} className="muted">None of this school's members is a thinker whose texts we hold.</td></tr>}</tbody></table>}
      {data?.shared && <table className="table sch-table"><thead><tr><th>Person cited by both</th><th className="num">Events, {data.school.name}</th><th className="num">Events, {data.other?.name}</th><th>Cited by</th></tr></thead>
        <tbody>{data.shared.map((c) => <tr key={c.person_id} className="static"><td>{c.name}</td><td className="num">{c.events}</td><td className="num">{c.other_events}</td>
          <td className="muted">{[...Object.keys(c.by), ...Object.keys(c.other_by)].filter((v, i, a) => a.indexOf(v) === i).join(', ')}</td></tr>)}
          {!data.shared.length && <tr className="static"><td colSpan={4} className="muted">The held texts written by these schools' members share no cited person.</td></tr>}</tbody></table>}
    </>
  );
}

function Lists({ schoolId }: { schoolId: number }) {
  const demo = useDemo();
  const { data, err, reload } = useLoad(() => schoolsApi.lists(schoolId), [schoolId]);
  const { run } = useAction();
  if (data && !data.length) return <Empty title="No saved lists">{demo ? 'Lists saved from Citing papers or Citing authors appear here.' : 'Tick papers on Citing papers, or use Save these authors, to keep a list.'}</Empty>;
  return (
    <>
      <ErrorNote e={err} />
      {(data || []).map((l) => (
        <div key={l.id} className="panel slim">
          <div className="row-inline"><b>{l.name}</b><span className="tag">{l.kind}</span><span className="muted small">{l.items.length} items · {l.created_at.slice(0, 10)}</span><span className="spacer" />
            {!demo && <button className="x" onClick={async () => { await run('d', () => schoolsApi.deleteList(schoolId, l.id)); reload(); }}>×</button>}</div>
          <div className="muted small">{l.items.map((i) => i.label).join(' · ')}</div>
        </div>))}
    </>
  );
}
