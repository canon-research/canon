import { useEffect, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { useAction, useLoad } from '../ui';
import { Candidate, Circle, CIRCLES, Member, PersonHit, schoolsApi } from './api';
import { day } from './shared';
import { SuggestBox, TabProps } from './SchoolPage';

type Filter = 'all' | 'complete' | 'incomplete';

export default function MembersTab({ school, reloadSchool }: TabProps) {
  const demo = useDemo();
  const [cone, setCone] = useState(false);
  const [filter, setFilter] = useState<Filter>('all');
  const { data, err, reload } = useLoad(() => schoolsApi.members(school.id, cone), [school.id, cone]);
  const { data: cand, reload: reloadCand } = useLoad(() => schoolsApi.candidates(school.id), [school.id]);
  const { busy, err: aerr, run } = useAction();
  const rows = data?.members || [];
  const nHeld = rows.filter((m) => m.held).length;
  const shown = rows.filter((m) => filter === 'all' || (filter === 'complete') === m.held);
  const refresh = () => { reload(); reloadCand(); reloadSchool(); };
  const act = async (fn: () => Promise<unknown>) => { await run('x', fn); refresh(); };

  return (
    <>
      <ErrorNote e={err || aerr} />
      <div className="row-inline" style={{ margin: '4px 0 8px' }}>
        {([['all', 'Show all', rows.length], ['complete', 'Complete', nHeld], ['incomplete', 'Incomplete', rows.length - nHeld]] as [Filter, string, number][]).map(([k, l, n]) => (
          <button key={k} className={'chip' + (filter === k ? ' on' : '')} onClick={() => setFilter(k)}>{l}<span className="n">{n}</span></button>))}
        <span className="muted small" title={data?.note}>Complete = we hold a text by this person in this project; Incomplete = known only from citations.</span>
        <span className="spacer" />
        <label className="inline"><input type="checkbox" checked={cone} onChange={(e) => setCone(e.target.checked)} /> Include sub-schools (cone, each person once)</label>
      </div>
      <table className="table sch-table">
        <thead><tr><th>Person</th><th>Circle</th><th>Provenance</th><th className="num" title="Citation events in held texts">Cited (events)</th><th className="num" title="Held texts that cite this person">Texts citing</th>{!demo && <th />}</tr></thead>
        <tbody>
          {shown.map((m) => <Row key={m.person_id} m={m} school={school.id} demo={demo} act={act} />)}
          {!shown.length && <tr className="static"><td colSpan={6} className="muted">No members{filter !== 'all' ? ' in this filter' : ' yet'}.</td></tr>}
        </tbody>
      </table>

      {!demo && <AddMember schoolId={school.id} onDone={refresh} />}

      <div className="panel">
        <h3>Candidate members <span className="tag">rule-based</span></h3>
        <p className="muted small">People cited in the same held texts, and on the same pages, as this school's members (including sub-schools). Score: 0.7 × text overlap (cosine) + 0.3 × share of their pages that also cite a member. Evidence is listed under each name.</p>
        {(cand?.candidates || []).map((c) => <Cand key={c.person_id} c={c} demo={demo} onAdd={() => act(() => schoolsApi.addMember(school.id, { person_id: c.person_id, circle: c.score >= 0.5 ? 'member' : 'associate', note: 'suggested by co-citation' }))} />)}
        {cand && !cand.candidates.length && <div className="muted">No candidates: not enough texts cite this school's members together with others.</div>}
        {!demo && <><hr /><SuggestBox label="Queue suggestions for review" hint="Candidates go to the review queue (or apply at once if Autopilot is on)."
          call={(useAi) => schoolsApi.suggest({ action: 'members', school_id: school.id, use_ai: useAi })} after={refresh} /></>}
      </div>
    </>
  );
}

function Row({ m, school, demo, act }: { m: Member; school: number; demo: boolean; act: (fn: () => Promise<unknown>) => void }) {
  return (
    <tr className="static">
      <td>{m.held && m.thinker_id ? <a href={`#/thinker/${m.thinker_id}`}>{m.name}</a> : m.name}{!m.held && <span className="muted small"> · cited only</span>}</td>
      <td>{demo || !m.direct
        ? <span className={'sch-circle ' + m.circle}>{m.circle}</span>
        : <select value={m.circle} onChange={(e) => act(() => schoolsApi.patchMember(school, m.person_id, { circle: e.target.value as Circle }))}>{CIRCLES.map((c) => <option key={c}>{c}</option>)}</select>}
        {!m.direct && <span className="muted small"> via {m.from_school}</span>}</td>
      <td className="wrap">{m.added_by === 'ai' ? <span className="ai" title="Proposed by an AI step or rule and approved">AI</span> : <span className="tag">you</span>}{' '}
        <span className="muted small">{m.source || 'no source'} · {day(m.added_at)}{m.note ? ` · ${m.note}` : ''}</span></td>
      <td className="num">{m.events}</td><td className="num">{m.texts_citing}</td>
      {!demo && <td>{m.direct && <button className="x" title="Remove from this school" onClick={() => window.confirm(`Remove ${m.name} from this school?`) && act(() => schoolsApi.removeMember(school, m.person_id))}>×</button>}</td>}
    </tr>
  );
}

function Cand({ c, demo, onAdd }: { c: Candidate; demo: boolean; onAdd: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="sch-sugg">
      <div className="row-inline">
        <b>{c.name}</b><span className="pill amber" title="Co-citation score, 0 to 1">{c.score.toFixed(2)}</span>
        <span className="muted small">co-cited in {c.texts_co} of {c.texts_citing} texts citing them · on {c.pages_co} shared pages</span>
        <span className="spacer" /><button className="link small" onClick={() => setOpen(!open)}>{open ? 'Hide why' : 'Why?'}</button>
        {!demo && <button className="btn sm" onClick={onAdd}>Add</button>}
      </div>
      {open && <ul className="sch-why">{c.why.map((w) => <li key={w.work_id}>{w.title} ({w.thinker}, {w.year}) cites {w.members.join(', ')}</li>)}</ul>}
    </div>
  );
}

function AddMember({ schoolId, onDone }: { schoolId: number; onDone: () => void }) {
  const [q, setQ] = useState('');
  const [circle, setCircle] = useState<Circle>('member');
  const [hits, setHits] = useState<PersonHit[]>([]);
  const { busy, err, run } = useAction();
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return; }
    const t = setTimeout(() => schoolsApi.people(q, schoolId).then(setHits).catch(() => setHits([])), 200);
    return () => clearTimeout(t);
  }, [q, schoolId]);
  const add = async (body: { person_id?: number; person_name?: string }) => {
    if (await run('add', () => schoolsApi.addMember(schoolId, { ...body, circle }))) { setQ(''); onDone(); }
  };
  return (
    <div className="panel slim">
      <div className="row-inline">
        <b>Add a member</b>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search any cited person…" style={{ width: 260 }} />
        <select value={circle} onChange={(e) => setCircle(e.target.value as Circle)}>{CIRCLES.map((c) => <option key={c}>{c}</option>)}</select>
        <span className="muted small">Founder, member or associate. Anyone cited in your texts can be a member, not only thinkers you hold.</span>
      </div>
      <ErrorNote e={err} />
      {hits.map((h) => (
        <div key={h.person_id} className="row-inline" style={{ padding: '3px 0' }}>
          <span>{h.name}</span><span className="muted small">{h.events} citation events in held texts</span>
          {h.member ? <span className="sch-ok">already a member</span> : <button className="btn sm" disabled={!!busy} onClick={() => add({ person_id: h.person_id })}>Add as {circle}</button>}
        </div>))}
      {q.trim().length >= 2 && !hits.length && <div className="row-inline muted">No cited person matches. <button className="link" disabled={!!busy} onClick={() => add({ person_name: q })}>Add “{q}” as a new person</button></div>}
    </div>
  );
}

