import { Comments, ShareButton } from '../collab';
import { useEffect, useState } from 'react';
import './hypotheses.css';
import { api } from '../../api';
import { ErrorNote, ReaderTarget, useDemo } from '../../common';
import { AiMetaTag, Bar, Empty, useAction, useLoad } from '../ui';
import type { PageProps } from '../registry';
import ExportMenu from '../memos/ExportMenu';
import { memosApi } from '../memos/api';
import {
  ClaimTest, EvidenceLink, Hypothesis, HypothesisDetail, hypApi, Passage, STANCE_LABEL, STANCES, Stance, STATUSES, Status,
} from './api';

const go = (id?: number) => { window.location.hash = id ? `#/hypotheses/${id}` : '#/hypotheses'; };
const pct = (c: number) => c.toFixed(2);

function Counts({ c }: { c: Hypothesis['evidence'] }) {
  if (!c.total) return <span className="muted small">no evidence yet</span>;
  return (
    <span className="hy-counts" title="Evidence links by stance">
      <span className="g">{c.support} support</span><span className="a">{c.weaken} weaken</span><span className="r">{c.contradict} contradict</span><span className="m">{c.irrelevant} irrelevant</span>
    </span>
  );
}

export default function HypothesesPage({ seg, openReader }: PageProps) {
  const id = Number(seg[1]) || null;
  return id ? <Detail key={id} id={id} openReader={openReader} /> : <List openReader={openReader} />;
}

// ---------------------------------------------------------------- list

function List({ openReader }: { openReader: (t: ReaderTarget) => void }) {
  const demo = useDemo();
  const { data, err, reload } = useLoad(() => hypApi.list(), []);
  const { busy, err: aerr, run } = useAction();
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState('');
  const [statement, setStatement] = useState('');
  const [confidence, setConfidence] = useState(0.5);
  const [filter, setFilter] = useState<Status | 'all'>('all');
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const h = await run('create', () => hypApi.create({ title, statement, confidence }));
    if (h) go(h.id);
  };
  const shown = (data || []).filter((h) => filter === 'all' || h.status === filter);
  return (
    <div className="page">
      <div className="eyebrow">Writing</div>
      <h1>Hypotheses</h1>
      <p className="muted">A hypothesis is a claim you are testing. Link evidence to it (citation events, pages, passages, memos), mark each piece as supporting, weakening, contradicting or irrelevant, and keep the history of how your statement and confidence changed. Confidence is your own judgement; Canon never sets it.</p>
      <ErrorNote e={err || aerr} />
      <div className="row-inline">
        {!demo && <button className="btn primary" onClick={() => setCreating(!creating)}>New hypothesis</button>}
        <span className="spacer" />
        {(['all', ...STATUSES] as const).map((s) => <button key={s} className={'chip' + (filter === s ? ' on' : '')} onClick={() => setFilter(s)}>{s === 'all' ? 'All' : s}<span className="n">{(data || []).filter((h) => s === 'all' || h.status === s).length}</span></button>)}
      </div>
      {creating && (
        <form className="panel" onSubmit={create}>
          <label>Title<input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="A short name for the claim" required /></label>
          <label>Statement<textarea className="hy-statement" value={statement} onChange={(e) => setStatement(e.target.value)} placeholder="State the claim as one testable sentence" /></label>
          <label>Confidence you start with: {pct(confidence)}<input type="range" min={0} max={1} step={0.05} value={confidence} onChange={(e) => setConfidence(Number(e.target.value))} /></label>
          <button className="btn primary" disabled={!!busy || !title.trim()}>Create</button>
        </form>
      )}
      {data && data.length === 0 && !creating && <Empty title="No hypotheses yet">Write down a claim, then test it against the corpus.</Empty>}
      {shown.length > 0 && (
        <table className="table">
          <thead><tr><th>Hypothesis</th><th>Status</th><th>Your confidence (0–1)</th><th>Evidence links</th><th>Updated</th></tr></thead>
          <tbody>
            {shown.map((h) => (
              <tr key={h.id} onClick={() => go(h.id)}>
                <td><b>{h.title}</b><div className="muted small">{h.statement.length > 140 ? h.statement.slice(0, 140) + '…' : h.statement}</div>{h.tags.map((t) => <span key={t} className="tag" style={{ marginRight: 4 }}>{t}</span>)}</td>
                <td><span className={'hy-pill ' + h.status}>{h.status}</span></td>
                <td><span className="hy-conf"><Bar value={h.confidence} max={1} />{pct(h.confidence)}</span></td>
                <td><Counts c={h.evidence} /><div className="muted small">{h.evidence.total} total</div></td>
                <td className="muted small">{h.updated_at.slice(0, 10)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <FreeClaim hypotheses={data || []} openReader={openReader} onAdded={reload} />
    </div>
  );
}

function FreeClaim({ hypotheses, openReader, onAdded }: { hypotheses: Hypothesis[]; openReader: (t: ReaderTarget) => void; onAdded: () => void }) {
  const demo = useDemo();
  const [claim, setClaim] = useState('');
  const [res, setRes] = useState<ClaimTest | null>(null);
  const [target, setTarget] = useState(0);
  const { busy, err, run } = useAction();
  if (demo) return null;
  return (
    <div className="panel">
      <h3>Test any claim against the corpus</h3>
      <div className="muted small">Paste a claim that is not a hypothesis yet. Canon finds the closest passages in this project&apos;s texts and judges how each one fits. Nothing is saved to a hypothesis until you add it.</div>
      <textarea rows={2} value={claim} onChange={(e) => setClaim(e.target.value)} placeholder="e.g. Fiscal capacity and credit built the modern state." style={{ margin: '8px 0' }} />
      <div className="row-inline">
        <button className="btn primary sm" disabled={!!busy || !claim.trim()} onClick={async () => { const r = await run('t', () => hypApi.testClaim(claim)); if (r) setRes(r); }}>{busy ? 'Testing…' : 'Test claim'}</button>
        {res && hypotheses.length > 0 && (
          <label className="mm-inline">Add evidence to
            <select value={target} onChange={(e) => setTarget(Number(e.target.value))}><option value={0}>choose a hypothesis…</option>{hypotheses.map((h) => <option key={h.id} value={h.id}>{h.title}</option>)}</select>
          </label>
        )}
      </div>
      <ErrorNote e={err} />
      {res && <TestResults test={res} hypothesisId={target || undefined} openReader={openReader} onAdded={onAdded} />}
    </div>
  );
}

// ---------------------------------------------------------------- detail

function Detail({ id, openReader }: { id: number; openReader: (t: ReaderTarget) => void }) {
  const demo = useDemo();
  const { data: h, err, reload, setData } = useLoad(() => hypApi.get(id), [id]);
  const { busy, err: aerr, run } = useAction();
  const [statement, setStatement] = useState('');
  const [title, setTitle] = useState('');
  const [status, setStatus] = useState<Status>('open');
  const [conf, setConf] = useState(0.5);
  const [tags, setTags] = useState('');
  const [note, setNote] = useState('');
  useEffect(() => {
    if (h) { setStatement(h.statement); setTitle(h.title); setStatus(h.status); setConf(h.confidence); setTags(h.tags.join(', ')); }
  }, [h?.id, h?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!h) return <div className="page"><ErrorNote e={err} /></div>;
  const tagList = tags.split(',').map((t) => t.trim()).filter(Boolean);
  const changed = statement.trim() !== h.statement || status !== h.status || conf !== h.confidence;
  const dirty = changed || title !== h.title || tagList.join('|') !== h.tags.join('|');
  const save = async () => {
    const r = await run('save', () => hypApi.patch(id, { title, statement, status, confidence: conf, tags: tagList, note }));
    if (r) { setData(r); setNote(''); }
  };
  const outline = async () => { const m = await run('outline', () => memosApi.outline({ hypothesis_id: id })); if (m) window.location.hash = `#/memos/${m.id}`; };
  const remove = async () => {
    if (!window.confirm(`Delete “${h.title}” with its evidence links, history and test runs?`)) return;
    if (await run('del', () => hypApi.remove(id))) go();
  };
  return (
    <div className="page wide">
      <a href="#/hypotheses" className="muted small">&larr; All hypotheses</a>
      <div className="eyebrow" style={{ marginTop: 6 }}>Hypothesis</div>
      <div className="row-inline">
        <input className="mm-title" style={{ flex: 1, fontSize: 22 }} value={title} onChange={(e) => setTitle(e.target.value)} disabled={demo} aria-label="Title" />
        <span className={'hy-pill ' + h.status}>{h.status}</span>
        <ShareButton kind="hypothesis" title={h.title} getSnapshot={() => h} />
      </div>
      <ErrorNote e={err || aerr} />
      <div className="hy-detail">
        <div>
          <div className="panel">
            <h3>Statement</h3>
            <textarea className="hy-statement" value={statement} onChange={(e) => setStatement(e.target.value)} disabled={demo} />
            <div className="row-inline" style={{ margin: '10px 0' }}>
              <label className="mm-inline">Status<select value={status} disabled={demo} onChange={(e) => setStatus(e.target.value as Status)}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></label>
              <label className="mm-inline">Your confidence: <b>{pct(conf)}</b><input className="hy-range" type="range" min={0} max={1} step={0.05} value={conf} disabled={demo} onChange={(e) => setConf(Number(e.target.value))} /></label>
              <label className="mm-inline">Tags<input value={tags} disabled={demo} onChange={(e) => setTags(e.target.value)} placeholder="comma separated" /></label>
            </div>
            {!demo && (
              <div className="row-inline">
                <input style={{ flex: 1 }} value={note} onChange={(e) => setNote(e.target.value)} placeholder={changed ? 'Revision note: why are you changing it?' : 'Revision note (kept when the statement, status or confidence changes)'} />
                <button className="btn primary" disabled={!dirty || !!busy} onClick={save}>{changed ? 'Save as new revision' : 'Save'}</button>
              </div>
            )}
          </div>

          <TestPanel h={h} openReader={openReader} onAdded={reload} />
          <EvidenceList h={h} openReader={openReader} onChanged={reload} />
          <Comments entity="hypothesis" id={h.id} suggest={{ field: 'statement', original: h.statement }} />
        </div>
        <div>
          <div className="panel slim">
            <h4>Evidence so far</h4>
            <Counts c={h.evidence} />
            <div className="muted small">{h.evidence.total} evidence link{h.evidence.total === 1 ? '' : 's'} in all</div>
            <div className="row-inline" style={{ marginTop: 8 }}>
              <span className="hy-conf">Confidence <Bar value={h.confidence} max={1} /> {pct(h.confidence)}</span>
            </div>
            {!demo && <div className="row-inline" style={{ marginTop: 8 }}>
              <button className="btn sm" disabled={!!busy || h.evidence.total === 0} onClick={outline} title="Build a numbered outline of the argument from this evidence">Draft an outline</button>
              <button className="btn sm no" onClick={remove}>Delete</button>
            </div>}
          </div>
          <ExportMenu kind="hypothesis" id={id} />
          <div className="panel slim">
            <h4>History</h4>
            <div className="hy-hist">
              {h.revisions.map((r, i) => {
                const prev = h.revisions[i + 1];
                const bits = prev ? [
                  r.status !== prev.status && `status ${prev.status} → ${r.status}`,
                  r.confidence !== prev.confidence && `confidence ${pct(prev.confidence)} → ${pct(r.confidence)}`,
                  r.statement !== prev.statement && 'statement edited'].filter(Boolean) : ['first statement'];
                return (
                  <div key={r.n}>
                    <b>r{r.n}</b> <span className="muted small">{r.created_at.slice(0, 16).replace('T', ' ')}</span>
                    <div className="small">{bits.join(' · ')}</div>
                    {r.note && <div className="small"><i>{r.note}</i></div>}
                    <details><summary className="muted small">statement at r{r.n}</summary><div className="small">{r.statement || '(empty)'}</div></details>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- evidence

function EvidenceList({ h, openReader, onChanged }: { h: HypothesisDetail; openReader: (t: ReaderTarget) => void; onChanged: () => void }) {
  const demo = useDemo();
  const { busy, err, run } = useAction();
  const act = async (fn: () => Promise<unknown>) => { await run('x', fn); onChanged(); };
  return (
    <div className="panel">
      <h3>Evidence ({h.evidence.total})</h3>
      <ErrorNote e={err} />
      {h.links.length === 0 && <div className="muted">Nothing linked yet. Test the claim above and add passages, or add evidence by hand.</div>}
      {STANCES.map((s) => {
        const items = h.links.filter((l) => l.stance === s);
        if (!items.length) return null;
        return (
          <div key={s}>
            <div className="row-inline" style={{ marginTop: 8 }}><span className={'hy-pill ' + s}>{STANCE_LABEL[s]}</span><span className="muted small">{items.length} link{items.length === 1 ? '' : 's'}</span></div>
            {items.map((l) => <Link key={l.id} l={l} demo={demo} busy={!!busy} openReader={openReader} act={act} />)}
          </div>
        );
      })}
      {!demo && <AddEvidence hid={h.id} onAdded={onChanged} />}
    </div>
  );
}

function Link({ l, demo, busy, openReader, act }: { l: EvidenceLink; demo: boolean; busy: boolean; openReader: (t: ReaderTarget) => void; act: (fn: () => Promise<unknown>) => void }) {
  return (
    <div className={'hy-ev ' + l.stance}>
      <div className="q">{l.excerpt ? `“${l.excerpt}”` : l.label}</div>
      <div className="src">
        {l.target_type === 'event' && <>{l.label} · </>}{l.target_type === 'memo' && l.target_id && <><a href={`#/memos/${l.target_id}`}>{l.label}</a> · </>}
        {l.work_title && <>{l.work_title}{l.year ? ` (${l.year})` : ''}, </>}
        {l.open && <button className="link" onClick={() => openReader(l.open!)} title="Open this page in the reader">p. {l.printed_page ?? l.page}</button>}
        {' · '}{l.added_by === 'ai' ? <span title="Suggested by the claim test (rules or AI) and accepted by you">suggested by AI</span> : 'added by you'}
        {l.note && <> · <i>{l.note}</i></>}
      </div>
      {!demo && (
        <div className="row-inline">
          <select value={l.stance} disabled={busy} onChange={(e) => act(() => hypApi.patchEvidence(l.id, { stance: e.target.value as Stance }))} aria-label="Stance">{STANCES.map((s) => <option key={s} value={s}>{STANCE_LABEL[s]}</option>)}</select>
          <button className="btn sm no" disabled={busy} onClick={() => act(() => hypApi.removeEvidence(l.id))}>Remove</button>
        </div>
      )}
    </div>
  );
}

function AddEvidence({ hid, onAdded }: { hid: number; onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const { data: works } = useLoad(async () => {
    const ts = await api.thinkers();
    return (await Promise.all(ts.map(async (t) => (await api.works(t.id)).map((w) => ({ ...w, thinker: t.name }))))).flat();
  }, []);
  const { data: memos } = useLoad(() => memosApi.list(), []);
  const [type, setType] = useState<'passage' | 'page' | 'memo'>('passage');
  const [work, setWork] = useState(0);
  const [page, setPage] = useState(1);
  const [memo, setMemo] = useState(0);
  const [quote, setQuote] = useState('');
  const [note, setNote] = useState('');
  const [stance, setStance] = useState<Stance>('support');
  const { busy, err, run } = useAction();
  if (!open) return <button className="btn sm" style={{ marginTop: 10 }} onClick={() => setOpen(true)}>Add evidence by hand</button>;
  const add = async () => {
    const body = type === 'memo' ? { target_type: 'memo', target_id: memo, stance, note }
      : { target_type: type, work_id: work, page, quote, stance, note };
    if (await run('add', () => hypApi.addEvidence(hid, body))) { setQuote(''); setNote(''); onAdded(); }
  };
  return (
    <div className="panel slim" style={{ background: 'var(--bg)' }}>
      <div className="row-inline">
        <select value={type} onChange={(e) => setType(e.target.value as typeof type)} aria-label="What to link"><option value="passage">A quoted passage</option><option value="page">A whole page</option><option value="memo">A memo</option></select>
        {type !== 'memo' ? (
          <>
            <select value={work} onChange={(e) => setWork(Number(e.target.value))} aria-label="Text"><option value={0}>choose a text…</option>{(works || []).map((w) => <option key={w.id} value={w.id}>{w.thinker.split(',')[0]} · {w.title.slice(0, 50)} ({w.year})</option>)}</select>
            <label className="mm-inline">Page<input type="number" min={1} value={page} onChange={(e) => setPage(Number(e.target.value))} style={{ width: 70 }} /></label>
          </>
        ) : (
          <select value={memo} onChange={(e) => setMemo(Number(e.target.value))} aria-label="Memo"><option value={0}>choose a memo…</option>{(memos || []).map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}</select>
        )}
        <select value={stance} onChange={(e) => setStance(e.target.value as Stance)} aria-label="Stance">{STANCES.map((s) => <option key={s} value={s}>{STANCE_LABEL[s]}</option>)}</select>
      </div>
      {type === 'passage' && <textarea rows={2} placeholder="Quote the passage" value={quote} onChange={(e) => setQuote(e.target.value)} style={{ margin: '6px 0' }} />}
      <div className="row-inline" style={{ marginTop: 6 }}>
        <input style={{ flex: 1 }} placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="btn primary sm" disabled={!!busy || (type === 'memo' ? !memo : !work || (type === 'passage' && !quote.trim()))} onClick={add}>Add</button>
        <button className="btn sm" onClick={() => setOpen(false)}>Close</button>
      </div>
      <ErrorNote e={err} />
    </div>
  );
}

// ---------------------------------------------------------------- testing a claim

function TestPanel({ h, openReader, onAdded }: { h: HypothesisDetail; openReader: (t: ReaderTarget) => void; onAdded: () => void }) {
  const demo = useDemo();
  const { data: thinkers } = useLoad(() => api.thinkers(), []);
  const [picked, setPicked] = useState<number[]>([]);
  const [shown, setShown] = useState<ClaimTest | null>(null);
  const { busy, err, run } = useAction();
  const latest = h.tests[0]?.id;
  useEffect(() => { if (latest) hypApi.getTest(latest).then(setShown).catch(() => {}); }, [latest]);
  const runTest = async () => { const r = await run('test', () => hypApi.test(h.id, { thinker_ids: picked, limit: 10 })); if (r) { setShown(r); onAdded(); } };
  return (
    <div className="panel">
      <h3>Test against the corpus</h3>
      <div className="muted small">Finds the pages in your project&apos;s texts closest to the statement (full-text search merged with embedding similarity), then judges how each passage fits. Judgments are labelled as rule-based or AI; read the passage before you add it.</div>
      {!demo && (
        <div className="row-inline" style={{ margin: '8px 0' }}>
          <span className="muted small">Search in</span>
          {(thinkers || []).map((t) => <button key={t.id} className={'chip' + (picked.includes(t.id) ? ' on' : '')} onClick={() => setPicked(picked.includes(t.id) ? picked.filter((x) => x !== t.id) : [...picked, t.id])}>{t.name.split(',')[0]}</button>)}
          <span className="muted small">{picked.length ? '' : 'all thinkers'}</span>
          <span className="spacer" />
          <button className="btn primary sm" disabled={!!busy} onClick={runTest}>{busy ? 'Testing…' : 'Test this claim'}</button>
        </div>
      )}
      <ErrorNote e={err} />
      {h.tests.length > 1 && (
        <div className="row-inline"><span className="muted small">Earlier runs</span>
          {h.tests.map((t, i) => <button key={t.id} className={'chip' + (shown?.id === t.id ? ' on' : '')} onClick={() => hypApi.getTest(t.id).then(setShown)}>{t.created_at.slice(0, 16).replace('T', ' ')}{i === 0 ? ' (latest)' : ''}</button>)}
        </div>
      )}
      {shown ? <TestResults test={shown} hypothesisId={h.id} openReader={openReader} onAdded={onAdded} /> : <div className="muted">{demo ? 'No test has been run.' : 'No test has been run yet.'}</div>}
    </div>
  );
}

function TestResults({ test, hypothesisId, openReader, onAdded }: { test: ClaimTest; hypothesisId?: number; openReader: (t: ReaderTarget) => void; onAdded: () => void }) {
  const demo = useDemo();
  const [added, setAdded] = useState<Set<string>>(new Set());
  const [stances, setStances] = useState<Record<number, Stance>>({});
  const [msg, setMsg] = useState('');
  const { busy, err, run } = useAction();
  useEffect(() => { setAdded(new Set()); setStances({}); setMsg(''); }, [test.id, hypothesisId]);
  const key = (p: Passage) => `${p.work_id}:${p.page}`;
  const add = async (p: Passage, i: number) => {
    if (!hypothesisId) return;
    const stance = stances[i] || p.stance;
    const r = await run('add', () => hypApi.addEvidence(hypothesisId, { target_type: 'passage', work_id: p.work_id, page: p.page, quote: p.excerpt, stance, note: p.reason, added_by: stance === p.stance ? 'ai' : 'human' }));
    if (r) { setAdded(new Set(added).add(key(p))); onAdded(); }
  };
  const propose = async () => {
    if (!hypothesisId) return;
    const r = await run('prop', () => hypApi.propose(test.id, hypothesisId));
    if (r) setMsg(`${r.proposals.length} proposal${r.proposals.length === 1 ? '' : 's'} sent to the Review queue.`);
  };
  const c = test.counts;
  return (
    <div>
      <div className="hy-summary">
        <div className="row-inline"><b>How well the claim fits</b><AiMetaTag meta={test.ai.summary} /><span className="muted small">{test.passages} passages examined: {c.support} support · {c.weaken} weaken · {c.contradict} contradict · {c.irrelevant} irrelevant</span></div>
        <div>{test.summary}</div>
        <div className="muted small">Claim tested: {test.claim}</div>
      </div>
      <ErrorNote e={err} />
      <div className="row-inline"><span className="muted small">Passage judgments by</span><AiMetaTag meta={test.ai.classify} />
        {!demo && hypothesisId && test.results.some((p) => p.stance !== 'irrelevant') && <button className="btn sm" disabled={!!busy} onClick={propose} title="Queue every passage that is not irrelevant for approval">Send all relevant passages to the Review queue</button>}
        {msg && <a href="#/queue" className="small">{msg} Open the queue</a>}
      </div>
      {test.results.map((p, i) => (
        <div key={key(p) + i} className={'hy-passage ' + p.stance}>
          <div className="row-inline">
            <span className={'hy-pill ' + p.stance}>{STANCE_LABEL[p.stance]}</span>
            <span className="muted small">{p.method === 'llm' ? 'AI judgment' : 'rule-based judgment'} · match {Math.round(p.score * 100)}% via {p.via.join(' + ')}</span>
            <span className="spacer" />
            <span className="small">{p.thinker.split(',')[0]}, {p.title.length > 60 ? p.title.slice(0, 60) + '…' : p.title}{p.year ? ` (${p.year})` : ''},{' '}
              <button className="link" onClick={() => openReader({ workId: p.work_id, page: p.page })} title="Open in reader">p. {p.printed_page ?? p.page}</button></span>
          </div>
          <div style={{ margin: '4px 0' }}>{p.excerpt}</div>
          <div className="muted small">{p.reason}</div>
          {!demo && hypothesisId && (
            <div className="row-inline" style={{ marginTop: 4 }}>
              {added.has(key(p)) ? <span className="small" style={{ color: 'var(--green)' }}>Added as evidence</span> : (
                <>
                  <select value={stances[i] || p.stance} onChange={(e) => setStances({ ...stances, [i]: e.target.value as Stance })} aria-label="Stance to add">{STANCES.map((s) => <option key={s} value={s}>{STANCE_LABEL[s]}</option>)}</select>
                  <button className="btn sm" disabled={!!busy} onClick={() => add(p, i)}>Add as evidence</button>
                </>
              )}
            </div>
          )}
        </div>
      ))}
      {test.results.length === 0 && <div className="muted">No passages matched the claim&apos;s key terms.</div>}
    </div>
  );
}
