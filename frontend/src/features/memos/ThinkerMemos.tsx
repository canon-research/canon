import { useState } from 'react';
import './memos.css';
import { ErrorNote, useDemo } from '../../common';
import type { ThinkerTabProps } from '../registry';
import { Empty, fmtUsd, useAction, useLoad } from '../ui';
import { AiBanner, AskAnswer } from './MemosPage';
import { Markdown } from './markdown';
import { AskResult, KIND_LABEL, Memo, MemoBrief, memosApi, shortDate } from './api';

function Versions({ memoId, stamp }: { memoId: number; stamp: string }) {
  const { data } = useLoad(() => memosApi.versions(memoId), [memoId, stamp]);
  if (!data?.length) return null;
  return (
    <details>
      <summary className="muted small">{data.length} version{data.length === 1 ? '' : 's'} of this essay (newest first)</summary>
      {data.map((v) => (
        <div key={v.n} className="small" style={{ padding: '2px 0' }}>
          <b>v{v.n}</b> · {v.created_at.slice(0, 16).replace('T', ' ')} · {v.source === 'generated' ? (v.method === 'llm' ? <>AI draft <span className="ai">AI</span> {v.ai_model} · {fmtUsd(v.cost_usd)}</> : 'rule-based draft') : v.source}
          <span className="muted"> · +{v.added} −{v.removed} lines</span>
          {v.note && <span className="muted"> · {v.note}</span>}
        </div>
      ))}
      <a className="small" href={`#/memos/${memoId}`}>Open in Memos to compare and restore versions</a>
    </details>
  );
}

/** Thinker tab "Memos": the author-analysis essay with versions and cost, "Ask about this author", and memos attached to the thinker. */
export default function ThinkerMemos({ thinkerId, stats, openReader }: ThinkerTabProps) {
  const demo = useDemo();
  const { data: memos, reload, err } = useLoad(() => memosApi.list(), []);
  const tid = String(thinkerId);
  const mine = (memos || []).filter((m) => m.attachments.some((a) => (a.entity === 'thinker' && a.id === tid) || (a.entity === 'pair' && a.id.split('-').includes(tid))));
  const analysis = mine.find((m) => m.generator === 'author_analysis');
  const { data: essay, reload: reloadEssay, setData: setEssay } = useLoad<Memo | null>(() => (analysis ? memosApi.get(analysis.id) : Promise.resolve(null)), [analysis?.id, analysis?.updated_at]);
  const { busy, err: aerr, run } = useAction();
  const [question, setQuestion] = useState('');
  const [ans, setAns] = useState<AskResult | null>(null);
  const name = stats?.name || 'this author';

  const generate = async () => { const m = await run('gen', () => memosApi.authorAnalysis(thinkerId)); if (m) { setEssay(m); await reload(); reloadEssay(); } };
  const ask = async () => { const r = await run('ask', () => memosApi.ask(thinkerId, question)); if (r) setAns(r); };
  const saveAnswer = async () => { const r = await run('save', () => memosApi.ask(thinkerId, question, true)); if (r) { setAns(r); reload(); } };
  const create = async () => {
    const m = await run('new', () => memosApi.create({ title: `Memo on ${name}`, attachments: [{ entity: 'thinker', id: thinkerId }] }));
    if (m) window.location.hash = `#/memos/${m.id}`;
  };
  const others: MemoBrief[] = mine.filter((m) => m !== analysis);

  return (
    <div>
      <ErrorNote e={err || aerr} />
      <div className="panel">
        <div className="row-inline">
          <h3 style={{ margin: 0 }}>Author analysis: the CITES essay</h3>
          {essay && <span className="muted small">{essay.versions} version{essay.versions === 1 ? '' : 's'} · last {shortDate(essay.updated_at)}{essay.ai_generated ? ` · ${essay.ai_model} · ${fmtUsd(essay.cost_usd)}` : ' · rule-based'}</span>}
          <span className="spacer" />
          {essay && <a className="btn sm" href={`#/memos/${essay.id}`}>Open and edit</a>}
          {!demo && <button className="btn sm primary" disabled={!!busy} onClick={generate}>{busy === 'gen' ? 'Writing…' : essay ? 'Write a new version' : 'Write the essay'}</button>}
        </div>
        {essay ? (
          <>
            <AiBanner memo={essay} />
            <Markdown text={essay.body} refs={essay.refs} />
            <Versions memoId={essay.id} stamp={essay.updated_at} />
          </>
        ) : (
          <p className="muted">No essay yet. It summarises whom {name} cites most, the deepest engagements (when engagement judgments exist) and how the citing changes over time. Without an AI provider it is a structured draft built from the citation counts; with one, a model writes it up, and the model and cost are shown on every version.</p>
        )}
      </div>

      <div className="panel">
        <h3>Ask about this author</h3>
        <div className="muted small">Finds the closest passages in {name}&apos;s held texts and answers from them, with page links.</div>
        {!demo && (
          <div className="row-inline" style={{ margin: '8px 0' }}>
            <input style={{ flex: 1 }} placeholder={`What does ${name.split(',')[0]} say about…?`} value={question} onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && question.trim()) ask(); }} />
            <button className="btn primary sm" disabled={!!busy || !question.trim()} onClick={ask}>{busy === 'ask' ? 'Searching…' : 'Ask'}</button>
          </div>
        )}
        {demo && <div className="muted small">Asking is switched off in the read-only demo.</div>}
        {ans && <AskAnswer r={ans} onSave={ans.memo_id ? undefined : saveAnswer} openReader={openReader} />}
        {ans?.memo_id && <div className="muted small">Saved as a memo: <a href={`#/memos/${ans.memo_id}`}>open it</a>.</div>}
      </div>

      <div className="panel">
        <div className="row-inline"><h3 style={{ margin: 0 }}>Memos about {name}</h3><span className="spacer" />{!demo && <button className="btn sm" disabled={!!busy} onClick={create}>New memo</button>}</div>
        {others.length === 0 && <div className="muted" style={{ marginTop: 8 }}>No other memos are attached to this thinker yet.</div>}
        {others.map((m) => (
          <a key={m.id} className="mm-item" href={`#/memos/${m.id}`} style={{ marginTop: 6 }}>
            <div className="t">{m.title}</div>
            <div className="x">{m.excerpt}</div>
            <div className="m"><span className="tag">{KIND_LABEL[m.kind]}</span>{m.ai_generated && <span className="ai">AI</span>}<span className="muted small">{m.words} words · {shortDate(m.updated_at)}</span></div>
          </a>
        ))}
        {!memos && <Empty title="Loading" />}
      </div>
    </div>
  );
}
