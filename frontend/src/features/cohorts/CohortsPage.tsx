import { Fragment, useState } from 'react';
import { api } from '../../api';
import { ErrorNote, useDemo, yearsLabel } from '../../common';
import { AiMetaTag, Empty, useAction, useLoad, fmtUsd } from '../ui';
import type { PageProps } from '../registry';
import { Cohort, cohortsApi, Member, Step, StepInfo } from './api';
import './cohorts.css';

const STEP_LABEL: Record<string, string> = { plan: 'Plan', members: 'Name members', check: 'Check the ledger', dossiers: 'Dossiers', memo: 'Synthesis memo' };
const STEP_ORDER: Step[] = ['plan', 'members', 'check', 'dossiers', 'memo'];
const STATUS_LABEL: Record<string, string> = { draft: 'draft', planned: 'plan written', members: 'members named', checked: 'members checked', dossiers: 'dossiers written', done: 'done', stopped: 'stopped' };

export default function CohortsPage({ seg }: PageProps) {
  const id = Number(seg[1]);
  return id ? <CohortView id={id} /> : <CohortList />;
}

function CohortList() {
  const demo = useDemo();
  const { data, err, reload } = useLoad(() => cohortsApi.list(), []);
  const { data: thinkers } = useLoad(() => api.thinkers(), []);
  const { busy, err: aerr, run } = useAction();
  const [phrase, setPhrase] = useState('');
  const [tid, setTid] = useState(0);
  const [cap, setCap] = useState(10);
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const c = await run('create', () => cohortsApi.create({ phrase, thinker_id: tid || thinkers![0].id, cap_usd: cap }));
    if (c) window.location.hash = `#/cohorts/${c.id}`;
  };
  return (
    <div className="page">
      <div className="eyebrow">Cohorts</div>
      <h1>Test a school or debate against a thinker</h1>
      <p className="muted">A cohort is a school, a tradition or a debate named by a phrase, tested against one thinker: who belongs to it, whether the thinker ever cites them, and how. Every step runs with or without AI and shows what it cost.</p>
      <ErrorNote e={err || aerr} />
      {!demo && thinkers && (
        <form className="panel" onSubmit={create}>
          <h3>New cohort</h3>
          <div className="row" style={{ alignItems: 'flex-end' }}>
            <label style={{ flex: 3 }}>Phrase<input value={phrase} onChange={(e) => setPhrase(e.target.value)} placeholder="A phrase or concept your thinker uses" required /></label>
            <label>Tested against<select value={tid || thinkers[0]?.id} onChange={(e) => setTid(Number(e.target.value))}>
              {thinkers.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
            <label style={{ flex: '0 0 130px' }}>Spending cap (USD)<input type="number" min={0} step={1} value={cap} onChange={(e) => setCap(Number(e.target.value))} /></label>
            <button className="btn primary" disabled={!!busy || !phrase.trim() || !thinkers.length}>Create</button>
          </div>
        </form>
      )}
      {data && data.length === 0 && <Empty title="No cohorts yet">Name a school or debate above to start.</Empty>}
      {data && data.length > 0 && (
        <table className="table coh-list"><thead><tr><th>Phrase</th><th>Tested against</th><th>Status</th><th className="num">Members</th><th className="num">Engaged</th><th className="num">Never cited</th><th className="num">Spent</th><th /></tr></thead>
          <tbody>{data.map((c) => (
            <tr key={c.id} onClick={() => { window.location.hash = `#/cohorts/${c.id}`; }}>
              <td><b>{c.phrase}</b>{c.thesis && <div className="muted small">{c.thesis}</div>}</td><td>{c.thinker}</td><td><span className="tag">{STATUS_LABEL[c.status] || c.status}</span></td>
              <td className="num">{c.members}</td><td className="num">{c.engaged}</td><td className="num">{c.never_cited}</td><td className="num">{fmtUsd(c.spent_usd)} of {fmtUsd(c.cap_usd)}</td>
              <td>{!demo && <button className="x" title="Delete" onClick={(e) => { e.stopPropagation(); if (window.confirm(`Delete the cohort "${c.phrase}"?`)) run('del', () => cohortsApi.remove(c.id)).then(reload); }}>✕</button>}</td>
            </tr>))}</tbody></table>
      )}
    </div>
  );
}

function CohortView({ id }: { id: number }) {
  const demo = useDemo();
  const { data: c, err, setData, reload } = useLoad(() => cohortsApi.get(id), [id]);
  const { busy, err: aerr, run } = useAction();
  const [note, setNote] = useState('');
  const [open, setOpen] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [circle, setCircle] = useState('member');
  if (!c) return <div className="page"><ErrorNote e={err} /><p className="muted">Loading…</p></div>;
  const stopped = c.status === 'stopped';

  const step = async (s: Step) => {
    setNote('');
    const r = await run(s, () => cohortsApi.step(id, s));
    if (!r) { reload(); return; }
    setData(r.cohort);
    if (r.blocked) setNote(r.blocked);
    else if (s === 'all') setNote(r.ran?.length ? `Ran: ${r.ran.map((x) => STEP_LABEL[x] || x).join(', ')}.` : 'Nothing left to run.');
  };
  const apply = async (fn: () => Promise<unknown>) => { await run('x', fn); reload(); };
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await run('add', () => cohortsApi.addMember(id, name, circle))) { setName(''); reload(); }
  };
  const done = (s: string) => !!c.steps[s];
  const stepMeta = (s: string, info?: StepInfo) => info ? <><AiMetaTag meta={info} /> <span>{info.cost_usd > 0 ? fmtUsd(info.cost_usd) : 'free'}</span></> : <span>est. {c.estimates[s] ? `≈ ${fmtUsd(c.estimates[s])}` : 'free'}</span>;

  return (
    <div className="page wide">
      <a className="muted" href="#/cohorts">← All cohorts</a>
      <div className="eyebrow" style={{ marginTop: 6 }}>Cohort · tested against {c.thinker}</div>
      <h1>{c.phrase}</h1>
      {c.thesis && <div className="coh-thesis">{c.thesis} <AiMetaTag meta={c.steps.memo} /></div>}
      <ErrorNote e={err || aerr} />
      {note && <div className="panel slim">{note}</div>}

      <div className="panel coh-status">
        <span className="line">{c.status_line}</span><span className="spacer" />
        <span className="tag">{STATUS_LABEL[c.status] || c.status}</span>
        {!demo && <>
          <label className="small muted row-inline" style={{ margin: 0 }}>Cap $
            <input type="number" min={0} step={1} value={c.cap_usd} style={{ width: 70 }}
              onChange={(e) => setData({ ...c, cap_usd: Number(e.target.value) })} onBlur={() => apply(() => cohortsApi.patch(id, { cap_usd: c.cap_usd }))} /></label>
          <button className="btn sm" onClick={() => apply(() => cohortsApi.patch(id, { stopped: !stopped }))}>{stopped ? 'Resume' : 'Stop'}</button>
        </>}
      </div>

      <div className="coh-steps">
        {STEP_ORDER.map((s, i) => (
          <div key={s} className={'coh-step' + (done(s) ? ' done' : '')}>
            <span className="n">Step {i + 1}</span>
            <b>{STEP_LABEL[s]}</b>
            <span className="meta">{stepMeta(s, c.steps[s])}</span>
            {!demo && <button className="btn sm" disabled={!!busy || stopped} onClick={() => step(s)}>{busy === s ? 'Working…' : done(s) ? (s === 'dossiers' ? 'Write missing' : 'Run again') : 'Run'}</button>}
          </div>
        ))}
        <div className="coh-step">
          <span className="n">Everything</span><b>Run all remaining</b>
          <span className="meta">≈ {fmtUsd(c.estimates.remaining || 0)} (cap {fmtUsd(c.cap_usd)})</span>
          {!demo && <button className="btn primary sm" disabled={!!busy || stopped} onClick={() => step('all')}>{busy === 'all' ? 'Working…' : 'Run all remaining'}</button>}
        </div>
      </div>

      {c.plan && (
        <details className="panel" open={!c.member_list.length}>
          <summary><b>The plan</b> <span className="muted small">{c.plan_model === 'heuristic' ? 'rule-based' : c.plan_model}</span></summary>
          <div className="coh-plan" style={{ marginTop: 8 }}>{c.plan}</div>
        </details>
      )}

      <div className="panel">
        <h3>Members <span className="muted small">{c.member_list.length} named · strike a member to leave them out of the dossiers and the memo</span></h3>
        {c.member_list.length === 0 ? <div className="muted">No members yet. Run “Name members”{demo ? '' : ' or add some by hand below'}.</div> : (
          <table className="table coh-table">
            <thead><tr><th>Member</th><th>Circle</th><th>Origin</th><th>Engaged</th><th className="num">Events</th><th className="num">Texts</th><th>Years</th><th className="num" title="Works by this person held in the library / distinct works of theirs the thinker cites">Works held / cited</th><th>Lenses</th><th>Dossier</th><th /></tr></thead>
            <tbody>{c.member_list.map((m) => <MemberRow key={m.id} m={m} open={open === m.id} toggle={() => setOpen(open === m.id ? null : m.id)}
              demo={demo} busy={busy} onAgain={() => apply(async () => { await cohortsApi.again(id, m.id); setOpen(m.id); })}
              onDecide={(d) => apply(() => cohortsApi.patchMember(id, m.id, { decision: d }))}
              onRemove={() => apply(() => cohortsApi.removeMember(id, m.id))} />)}</tbody>
          </table>
        )}
        {!demo && (
          <form className="coh-add" onSubmit={add}>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="Add a member: Surname, Given" />
            <select value={circle} onChange={(e) => setCircle(e.target.value)}><option>founder</option><option>member</option><option>associate</option></select>
            <button className="btn sm" disabled={!name.trim() || !!busy}>Add member</button>
            <span className="muted small">Names are matched to people in the ledger; doubtful matches are flagged.</span>
          </form>
        )}
      </div>

      {c.memo && (
        <div className="panel">
          <h3>Synthesis memo <AiMetaTag meta={c.steps.memo} /></h3>
          <Md text={c.memo} />
        </div>
      )}
    </div>
  );
}

function MemberRow({ m, open, toggle, demo, busy, onAgain, onDecide, onRemove }: {
  m: Member; open: boolean; toggle: () => void; demo: boolean; busy: string; onAgain: () => void; onDecide: (d: string) => void; onRemove: () => void;
}) {
  const struck = m.decision === 'strike';
  return (
    <Fragment>
      <tr className={(struck ? 'struck ' : '') + (m.checked && !m.engaged ? 'never' : '')}>
        <td className="wrap"><b>{m.name}</b>
          {m.match_note && m.person_id !== null && m.match_note !== 'exact name match' && m.match_note !== 'chosen from the ledger' && <div className="muted small" title="How the name was matched to a person in the ledger">{m.match_note}</div>}
          {m.person_id === null && m.match_note && <div className="muted small">{m.match_note}</div>}
          {m.why && <div className="muted small">{m.why}</div>}</td>
        <td><span className={'tag circle-' + m.circle}>{m.circle}</span></td>
        <td><span className="tag" title={{ ai: 'proposed by an AI model', rule: 'proposed by a rule from the ledger', human: 'added by you', school: 'taken from a school' }[m.origin]}>{m.origin}</span></td>
        <td>{!m.checked ? <span className="muted">not checked</span> : m.engaged ? <span className="tag eng">engaged</span> : <span className="tag never">never cited</span>}</td>
        <td className="num">{m.checked ? m.events : '–'}</td><td className="num">{m.checked ? m.texts : '–'}</td>
        <td>{m.engaged ? yearsLabel(m.year_first, m.year_last) : ''}</td>
        <td className="num">{m.checked ? `${m.works_held} / ${m.works_cited}` : '–'}</td>
        <td>{m.lenses.map((l) => <span key={l} className="tag" style={{ marginRight: 3 }}>{l}</span>)}</td>
        <td>{m.dossier ? <button className="link" onClick={toggle}>{open ? 'Hide' : 'Read'}</button> : <span className="muted">{m.engaged ? 'not written' : '–'}</span>}
          {m.dossier && <div className="muted small"><AiMetaTag meta={{ method: m.dossier_model === 'heuristic' ? 'heuristic' : 'llm', provider: '', model: m.dossier_model.split(':')[1] || null, cost_usd: m.dossier_cost, note: '' }} /></div>}</td>
        <td className="keep">{!demo && <span className="row-inline">
          {m.engaged && !struck && <button className="btn sm" disabled={!!busy} onClick={onAgain} title="Re-check this member and write the dossier again">again</button>}
          <button className={'btn sm ' + (struck ? 'ok active' : 'no')} onClick={() => onDecide(struck ? 'keep' : 'strike')}>{struck ? 'keep' : 'strike'}</button>
          <button className="x" title="Remove from the cohort" onClick={onRemove}>✕</button></span>}</td>
      </tr>
      {open && m.dossier && <tr className="dossier-row"><td colSpan={11}><div className="coh-dossier">{m.dossier}</div></td></tr>}
    </Fragment>
  );
}

/** Just enough markdown for the memo: ## headings, - bullets, **bold**. */
function Md({ text }: { text: string }) {
  const inline = (s: string) => s.split(/(\*\*[^*]+\*\*)/g).map((p, i) => p.startsWith('**') ? <b key={i}>{p.slice(2, -2)}</b> : p);
  const out: React.ReactNode[] = [];
  let list: string[] = [];
  const flush = () => { if (list.length) { out.push(<ul key={out.length}>{list.map((l, i) => <li key={i}>{inline(l)}</li>)}</ul>); list = []; } };
  text.split('\n').forEach((line) => {
    if (/^\s*[-*] /.test(line)) { list.push(line.replace(/^\s*[-*] /, '')); return; }
    flush();
    if (/^#{1,4} /.test(line)) out.push(<h4 key={out.length}>{line.replace(/^#+ /, '')}</h4>);
    else if (line.trim()) out.push(<p key={out.length}>{inline(line)}</p>);
  });
  flush();
  return <div className="coh-md">{out}</div>;
}
