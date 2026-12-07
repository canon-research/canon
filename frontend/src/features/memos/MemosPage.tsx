import { Comments, ShareButton } from '../collab';
import { useEffect, useMemo, useState } from 'react';
import './memos.css';
import { api } from '../../api';
import { ErrorNote, useDemo } from '../../common';
import type { AIMeta } from '../../types';
import { AiMetaTag, Empty, fmtUsd, useAction, useLoad } from '../ui';
import type { PageProps } from '../registry';
import { hypApi } from '../hypotheses/api';
import ExportMenu from './ExportMenu';
import { Markdown } from './markdown';
import { AskResult, KIND_LABEL, KINDS, Memo, MemoBrief, MemoKind, memosApi, shortDate, VersionBrief } from './api';

const go = (id?: number) => { window.location.hash = id ? `#/memos/${id}` : '#/memos'; };

export function AiBanner({ memo }: { memo: Pick<Memo, 'ai_generated' | 'ai_model' | 'cost_usd' | 'generator'> }) {
  if (memo.ai_generated) {
    return <div className="mm-ai"><span className="ai">AI</span> This text was written by {memo.ai_model || 'a language model'}{memo.cost_usd > 0 ? ` (${fmtUsd(memo.cost_usd)})` : ''} from the facts in your data. Check every claim and citation against the sources before using it.</div>;
  }
  if (memo.generator) return <div className="muted small">Structured draft built from your data by rules (no language model). Edit freely; earlier versions are kept.</div>;
  return null;
}

export default function MemosPage({ seg }: PageProps) {
  const demo = useDemo();
  const selected = Number(seg[1]) || null;
  const { data: memos, err, reload } = useLoad(() => memosApi.list(), []);
  const [kind, setKind] = useState<MemoKind | 'all'>('all');
  const [att, setAtt] = useState('');
  const [q, setQ] = useState('');
  const { busy, err: aerr, run } = useAction();

  const attOptions = useMemo(() => {
    const m = new Map<string, string>();
    (memos || []).forEach((x) => x.attachments.forEach((a) => m.set(`${a.entity}:${a.id}`, `${a.entity}: ${a.label}`)));
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [memos]);
  const shown = (memos || []).filter((m) => (kind === 'all' || m.kind === kind)
    && (!att || m.attachments.some((a) => `${a.entity}:${a.id}` === att))
    && (!q || (m.title + ' ' + m.excerpt).toLowerCase().includes(q.toLowerCase())));
  const kindCount = (k: string) => (memos || []).filter((m) => k === 'all' || m.kind === k).length;

  const create = async () => {
    const m = await run('new', () => memosApi.create({ title: 'Untitled memo', body: '' }));
    if (m) { await reload(); go(m.id); }
  };

  return (
    <div className="page wide">
      <div className="eyebrow">Writing</div>
      <h1>Memos</h1>
      <p className="muted">Notes, analyses, essays and outlines for this project. Each save keeps a version. Cite held texts and cited works with the tokens the generators write, such as [@w12, p. 43]; exports turn them into Chicago, APA or MLA citations.</p>
      <ErrorNote e={err || aerr} />
      <div className="mm-grid">
        <div>
          <div className="row-inline">
            {!demo && <button className="btn primary sm" disabled={!!busy} onClick={create}>New memo</button>}
            <input placeholder="Filter memos" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
          </div>
          <div className="chiprow tight">
            {(['all', ...KINDS] as const).map((k) => (
              <button key={k} className={'chip' + (kind === k ? ' on' : '')} onClick={() => setKind(k)}>{k === 'all' ? 'All' : KIND_LABEL[k]}<span className="n">{kindCount(k)}</span></button>
            ))}
          </div>
          {attOptions.length > 0 && (
            <select value={att} onChange={(e) => setAtt(e.target.value)} style={{ width: '100%', marginBottom: 8 }} aria-label="Filter by what a memo is attached to">
              <option value="">Attached to anything</option>
              {attOptions.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          )}
          <div className="mm-list">
            {shown.map((m) => <MemoItem key={m.id} m={m} on={m.id === selected} />)}
            {memos && shown.length === 0 && <div className="muted">{memos.length ? 'No memo matches these filters.' : 'No memos yet.'}</div>}
          </div>
          {!demo && <Generators onMade={async (id) => { await reload(); go(id); }} />}
        </div>
        <div>
          {selected ? <MemoView key={selected} id={selected} onChanged={reload} /> : (
            <Empty title="Pick a memo">Choose one on the left, or start a new memo{demo ? '' : ' or generate a draft from your citation data'}.</Empty>
          )}
        </div>
      </div>
    </div>
  );
}

function MemoItem({ m, on }: { m: MemoBrief; on: boolean }) {
  return (
    <button className={'mm-item' + (on ? ' on' : '')} onClick={() => go(m.id)}>
      <div className="t">{m.pinned && <span title="Pinned">&#9679; </span>}{m.title}</div>
      <div className="x">{m.excerpt || 'Empty'}</div>
      <div className="m">
        <span className="tag">{KIND_LABEL[m.kind]}</span>
        {m.ai_generated && <span className="ai" title={`Written by ${m.ai_model || 'a language model'}`}>AI</span>}
        {m.generator && !m.ai_generated && <span className="tag" title="Built from your data by rules">rule-based</span>}
        <span className="muted small">{m.words} words · {m.versions} version{m.versions === 1 ? '' : 's'} · {shortDate(m.updated_at)}</span>
      </div>
    </button>
  );
}

function Generators({ onMade }: { onMade: (id: number) => void }) {
  const { data: thinkers } = useLoad(() => api.thinkers(), []);
  const { data: hyps } = useLoad(() => hypApi.list(), []);
  const [what, setWhat] = useState<'outline' | 'author' | 'pair' | 'ask'>('author');
  const [a, setA] = useState(0);
  const [b, setB] = useState(0);
  const [hid, setHid] = useState(0);
  const [question, setQuestion] = useState('');
  const [ans, setAns] = useState<AskResult | null>(null);
  const { busy, err, run } = useAction();
  useEffect(() => { if (thinkers?.length) { setA((x) => x || thinkers[0].id); setB((x) => x || thinkers[Math.min(1, thinkers.length - 1)].id); } }, [thinkers]);
  useEffect(() => { if (hyps?.length) setHid((x) => x || hyps[0].id); }, [hyps]);
  const T = ({ v, set, label }: { v: number; set: (n: number) => void; label: string }) => (
    <label className="mm-inline">{label}<select value={v} onChange={(e) => set(Number(e.target.value))}>{(thinkers || []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
  );
  const make = async () => {
    const m = what === 'author' ? await run('g', () => memosApi.authorAnalysis(a))
      : what === 'pair' ? await run('g', () => memosApi.pairMemo(a, b))
        : what === 'outline' ? await run('g', () => memosApi.outline({ hypothesis_id: hid })) : undefined;
    if (m) onMade(m.id);
  };
  const ask = async () => { const r = await run('g', () => memosApi.ask(a, question, false)); if (r) setAns(r); };
  const saveAnswer = async () => { const r = await run('g', () => memosApi.ask(a, question, true)); if (r?.memo_id) onMade(r.memo_id); };
  return (
    <div className="panel mm-gen" style={{ marginTop: 14 }}>
      <h3 style={{ margin: 0 }}>Generate a draft</h3>
      <div className="muted small">Drafts are built from your citation data by rules. With an AI provider connected, a language model writes them up and says so.</div>
      <select value={what} onChange={(e) => setWhat(e.target.value as typeof what)} aria-label="What to generate">
        <option value="author">Author analysis (CITES essay)</option>
        <option value="pair">Pair memo for two thinkers</option>
        <option value="outline">Outline from a hypothesis&apos; evidence</option>
        <option value="ask">Ask about an author</option>
      </select>
      <div className="row-inline">
        {(what === 'author' || what === 'ask') && <T v={a} set={setA} label="Thinker" />}
        {what === 'pair' && <><T v={a} set={setA} label="First" /><T v={b} set={setB} label="Second" /></>}
        {what === 'outline' && (
          <label className="mm-inline">Hypothesis
            <select value={hid} onChange={(e) => setHid(Number(e.target.value))}>{(hyps || []).map((h) => <option key={h.id} value={h.id}>{h.title}</option>)}</select>
          </label>
        )}
      </div>
      {what === 'ask' ? (
        <>
          <textarea rows={2} placeholder="What does this author say about…?" value={question} onChange={(e) => setQuestion(e.target.value)} />
          <div className="row-inline"><button className="btn primary sm" disabled={!!busy || !question.trim()} onClick={ask}>Ask</button></div>
          {ans && <AskAnswer r={ans} onSave={saveAnswer} />}
        </>
      ) : (
        <div className="row-inline">
          <button className="btn primary sm" disabled={!!busy || (what === 'outline' && !hid) || (what === 'pair' && a === b)} onClick={make}>{busy ? 'Working…' : 'Generate'}</button>
          {what === 'pair' && a === b && <span className="muted small">Choose two different thinkers.</span>}
        </div>
      )}
      <ErrorNote e={err} />
    </div>
  );
}

export function AskAnswer({ r, onSave, openReader }: { r: AskResult; onSave?: () => void; openReader?: (t: { workId: number; page: number }) => void }) {
  const refs = Object.fromEntries(r.sources.map((s) => [`w${s.work_id}`, { label: `${s.title}`, entry: s.title }]));
  return (
    <div className="mm-src">
      <div className="row-inline"><b>Answer</b><AiMetaTag meta={r.ai as AIMeta} />{r.ai.method === 'llm' && <span className="muted small">Written by a model from the passages below; verify against them.</span>}</div>
      <Markdown text={r.answer} refs={refs} />
      {r.sources.map((s) => (
        <div key={s.n} className="small" style={{ margin: '6px 0' }}>
          <b>[{s.n}]</b> {s.title}{s.year ? ` (${s.year})` : ''}, {openReader
            ? <button className="link" onClick={() => openReader({ workId: s.work_id, page: s.page })}>p. {s.printed_page ?? s.page}</button>
            : <a href={`#/search`}>p. {s.printed_page ?? s.page}</a>}
          <div className="muted">{s.excerpt}</div>
        </div>
      ))}
      {onSave && <button className="btn sm" onClick={onSave}>Save as memo</button>}
    </div>
  );
}

function MemoView({ id, onChanged }: { id: number; onChanged: () => void }) {
  const demo = useDemo();
  const { data: memo, err, setData } = useLoad(() => memosApi.get(id), [id]);
  const [tab, setTab] = useState<'edit' | 'versions' | 'export'>('edit');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [note, setNote] = useState('');
  const { busy, err: aerr, run } = useAction();
  useEffect(() => { if (memo) { setTitle(memo.title); setBody(memo.body); } }, [memo?.id, memo?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!memo) return <ErrorNote e={err} />;
  const dirty = title !== memo.title || body !== memo.body;
  const save = async () => {
    const m = await run('save', () => memosApi.patch(id, { title, body, note }));
    if (m) { setData(m); setNote(''); onChanged(); }
  };
  const patch = async (b: Parameters<typeof memosApi.patch>[1]) => { const m = await run('p', () => memosApi.patch(id, b)); if (m) { setData(m); onChanged(); } };
  const remove = async () => {
    if (!window.confirm(`Delete “${memo.title}” and all its versions?`)) return;
    if (await run('del', () => memosApi.remove(id))) { onChanged(); go(); }
  };
  return (
    <div className="panel" style={{ margin: 0 }}>
      <div className="row-inline">
        <input className="mm-title" value={title} disabled={demo} onChange={(e) => setTitle(e.target.value)} aria-label="Title" />
      </div>
      <div className="row-inline" style={{ margin: '8px 0' }}>
        <select value={memo.kind} disabled={demo} onChange={(e) => patch({ kind: e.target.value as MemoKind })} aria-label="Kind">
          {KINDS.map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
        </select>
        <button className={'btn sm' + (memo.pinned ? ' active' : '')} disabled={demo} onClick={() => patch({ pinned: !memo.pinned })}>{memo.pinned ? 'Pinned' : 'Pin'}</button>
        <span className="muted small">{memo.words} words · {memo.versions} version{memo.versions === 1 ? '' : 's'} · saved {shortDate(memo.updated_at)}</span>
        <span className="spacer" />
        <ShareButton kind="memo" title={memo.title} getSnapshot={() => ({ title: memo.title, body: memo.body, kind: memo.kind })} />
        {!demo && <button className="btn sm no" onClick={remove}>Delete</button>}
      </div>
      <Attachments memo={memo} onChange={(atts) => patch({ attachments: atts })} />
      <AiBanner memo={memo} />
      <div className="tabs">
        {(['edit', 'versions', 'export'] as const).map((t) => <a key={t} className={tab === t ? 'active' : ''} href="#" onClick={(e) => { e.preventDefault(); setTab(t); }}>{{ edit: 'Write', versions: `Versions (${memo.versions})`, export: 'Export' }[t]}</a>)}
      </div>
      <ErrorNote e={aerr} />
      {tab === 'edit' && (
        <>
          <div className="mm-edit">
            {!demo && <textarea value={body} onChange={(e) => setBody(e.target.value)} spellCheck aria-label="Memo text (Markdown)" />}
            <div className="mm-preview"><Markdown text={body || '*Nothing written yet.*'} refs={memo.refs} /></div>
          </div>
          {!demo && (
            <div className="row-inline" style={{ marginTop: 8 }}>
              <button className="btn primary" disabled={!dirty || !!busy} onClick={save}>{dirty ? 'Save new version' : 'Saved'}</button>
              <input placeholder="Note for this version (optional)" value={note} onChange={(e) => setNote(e.target.value)} style={{ flex: 1 }} />
              <span className="muted small">Markdown: # headings, **bold**, *italic*, lists, &gt; quotes, links</span>
            </div>
          )}
        </>
      )}
      {tab === 'versions' && <Versions memo={memo} onRestored={(m) => { setData(m); onChanged(); setTab('edit'); }} />}
      {tab === 'export' && <ExportMenu kind="memo" id={id} />}
      <Comments entity="memo" id={memo.id} suggest={{ field: 'body', original: memo.body }} />
    </div>
  );
}

function Attachments({ memo, onChange }: { memo: Memo; onChange: (a: { entity: string; id: string }[]) => void }) {
  const demo = useDemo();
  const { data: thinkers } = useLoad(() => (demo ? Promise.resolve([]) : api.thinkers()), [demo]);
  const { data: hyps } = useLoad(() => (demo ? Promise.resolve([]) : hypApi.list()), [demo]);
  const [add, setAdd] = useState('');
  const cur = memo.attachments.map((a) => ({ entity: a.entity, id: a.id }));
  const options = [...(thinkers || []).map((t) => [`thinker:${t.id}`, `Thinker: ${t.name}`]), ...(hyps || []).map((h) => [`hypothesis:${h.id}`, `Hypothesis: ${h.title}`])]
    .filter(([k]) => !cur.some((c) => `${c.entity}:${c.id}` === k));
  return (
    <div className="row-inline">
      <span className="muted small">Attached to</span>
      {memo.attachments.length === 0 && <span className="muted small">nothing</span>}
      {memo.attachments.map((a) => (
        <span key={`${a.entity}:${a.id}`} className="tag mm-att" title={a.entity}>
          {a.route ? <a href={a.route}>{a.label}</a> : a.label}
          {!demo && <button aria-label={`Detach ${a.label}`} onClick={() => onChange(cur.filter((c) => !(c.entity === a.entity && c.id === a.id)))}>×</button>}
        </span>
      ))}
      {!demo && options.length > 0 && (
        <select value={add} onChange={(e) => { const [en, id] = e.target.value.split(':'); setAdd(''); if (en) onChange([...cur, { entity: en, id }]); }} aria-label="Attach to…">
          <option value="">Attach to…</option>
          {options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      )}
    </div>
  );
}

function Versions({ memo, onRestored }: { memo: Memo; onRestored: (m: Memo) => void }) {
  const demo = useDemo();
  const { data: vs } = useLoad(() => memosApi.versions(memo.id), [memo.id, memo.updated_at]);
  const [n, setN] = useState<number | null>(null);
  const { data: v } = useLoad(() => (n ? memosApi.version(memo.id, n) : Promise.resolve(null)), [memo.id, n]);
  const { busy, err, run } = useAction();
  useEffect(() => { if (vs?.length && n === null) setN(vs[0].n); }, [vs, n]);
  const restore = async () => { const m = await run('r', () => memosApi.restore(memo.id, n!)); if (m) onRestored(m); };
  const label = (x: VersionBrief) => (x.source === 'generated' ? (x.method === 'llm' ? 'AI draft' : 'rule-based draft') : x.source);
  return (
    <div>
      <div className="muted small" style={{ marginBottom: 6 }}>Every save and every generated draft is kept. Lines added and removed are counted against the version before.</div>
      <div style={{ maxHeight: 240, overflow: 'auto', border: '1px solid var(--line)', borderRadius: 6 }}>
        {(vs || []).map((x) => (
          <div key={x.n} className={'mm-ver' + (x.n === n ? ' on' : '')} onClick={() => setN(x.n)}>
            <b>v{x.n}</b>
            <span>{label(x)}{x.ai_generated && <> <span className="ai">AI</span> {x.ai_model}{x.cost_usd > 0 ? ` · ${fmtUsd(x.cost_usd)}` : ''}</>}{x.note ? <span className="muted"> · {x.note}</span> : null}</span>
            <span className="muted small">+{x.added} −{x.removed} lines · {x.words} words · {x.created_at.slice(0, 16).replace('T', ' ')}</span>
          </div>
        ))}
      </div>
      <ErrorNote e={err} />
      {v && (
        <>
          <div className="row-inline" style={{ margin: '10px 0 4px' }}>
            <b>Changes in v{v.n}</b>
            <span className="spacer" />
            {!demo && n !== vs?.[0]?.n && <button className="btn sm" disabled={!!busy} onClick={restore}>Restore v{v.n} as a new version</button>}
          </div>
          <div className="mm-diff">
            {v.diff.length === 0 ? <span className="muted">No text changes.</span> : v.diff.map((l, i) => <span key={i} className={l.startsWith('+') ? 'add' : l.startsWith('-') ? 'del' : l.startsWith('@@') ? 'hunk' : ''}>{l || ' '}</span>)}
          </div>
        </>
      )}
    </div>
  );
}
