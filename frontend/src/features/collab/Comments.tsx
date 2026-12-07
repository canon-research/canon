import { useMemo, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { useAction, useLoad } from '../ui';
import { CommentT, Suggestion, collabApi } from './api';
import './collab.css';

const when = (s: string | null) => (s ? new Date(s).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '');

function CommentView({ c, onChange, reply }: { c: CommentT; onChange: () => void; reply?: () => void }) {
  const demo = useDemo();
  const { err, run } = useAction();
  const act = (fn: () => Promise<unknown>) => run('x', fn).then(onChange);
  const accept = async () => {
    try { await collabApi.accept(c.id); onChange(); } catch (e) {
      if (e instanceof Error && e.message.startsWith('409') && window.confirm(`${e.message.replace(/^409: /, '')}\n\nOverwrite the current text with the suggestion?`)) act(() => collabApi.accept(c.id, true));
      else run('x', async () => { throw e; });
    }
  };
  return (
    <div className="collab-c">
      <span className="who">{c.author}</span><span className="when">{when(c.created_at)}{c.edited_at ? ' · edited' : ''}</span>
      {c.body && <div className="body">{c.body}</div>}
      {c.suggestion && (
        <div className="collab-sug">
          <div className="muted">Suggested change to {c.suggestion.field} · {c.suggestion_status}</div>
          <div><del>{c.suggestion.original}</del></div><div><ins>{c.suggestion.proposed}</ins></div>
          {c.suggestion_status === 'pending' && !demo && <div className="acts" style={{ display: 'flex', gap: 6, marginTop: 6 }}>
            <button className="btn sm" onClick={accept}>Accept</button><button className="btn sm" onClick={() => act(() => collabApi.reject(c.id))}>Reject</button></div>}
        </div>
      )}
      {!demo && <div className="acts">
        {reply && <button onClick={reply}>Reply</button>}
        {!c.parent_id && <button onClick={() => act(() => collabApi.patchComment(c.id, { resolved: !c.resolved }))}>{c.resolved ? 'Reopen' : 'Resolve'}</button>}
        <button onClick={() => { if (window.confirm('Delete this comment?')) act(() => collabApi.deleteComment(c.id)); }}>Delete</button>
      </div>}
      <ErrorNote e={err} />
    </div>
  );
}

/** Threaded comments on anything with an id. Pass `suggest` (the field and its current text) to allow suggested edits. */
export default function Comments({ entity, id, suggest, title = 'Comments' }: {
  entity: string; id: string | number; suggest?: { field: string; original: string }; title?: string;
}) {
  const demo = useDemo();
  const { data, err, reload } = useLoad(() => collabApi.comments(entity, id), [entity, id]);
  const { busy, err: aerr, run } = useAction();
  const [text, setText] = useState('');
  const [proposed, setProposed] = useState<string | null>(null);
  const [replyTo, setReplyTo] = useState<number | null>(null);
  const [showResolved, setShowResolved] = useState(false);
  const threads = useMemo(() => {
    const tops = (data || []).filter((c) => !c.parent_id);
    return tops.map((t) => ({ top: t, replies: (data || []).filter((c) => c.parent_id === t.id) }));
  }, [data]);
  const open = threads.filter((t) => !t.top.resolved), done = threads.filter((t) => t.top.resolved);

  const send = async () => {
    const suggestion: Suggestion | undefined = proposed !== null && suggest ? { field: suggest.field, original: suggest.original, proposed } : undefined;
    const r = await run('send', () => collabApi.comment({ entity, entity_id: id, body: text, parent_id: replyTo ?? undefined, suggestion }));
    if (r) { setText(''); setProposed(null); setReplyTo(null); reload(); }
  };
  const thread = (t: { top: CommentT; replies: CommentT[] }) => (
    <div key={t.top.id} className={'collab-thread' + (t.top.resolved ? ' resolved' : '')}>
      <CommentView c={t.top} onChange={reload} reply={() => setReplyTo(t.top.id)} />
      {t.replies.map((r) => <div key={r.id} style={{ marginLeft: 14 }}><CommentView c={r} onChange={reload} /></div>)}
    </div>
  );
  return (
    <div className="panel">
      <h3>{title} <span className="muted">({open.length} open{done.length ? `, ${done.length} resolved` : ''})</span></h3>
      <ErrorNote e={err || aerr} />
      {!threads.length && <div className="muted">No comments yet.</div>}
      {open.map(thread)}
      {done.length > 0 && <button className="link" onClick={() => setShowResolved(!showResolved)}>{showResolved ? 'Hide' : 'Show'} resolved</button>}
      {showResolved && done.map(thread)}
      {!demo && (
        <div className="collab-form" style={{ marginTop: 10 }}>
          {replyTo && <div className="muted">Replying to a comment · <button className="link" onClick={() => setReplyTo(null)}>cancel</button></div>}
          <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder={replyTo ? 'Write a reply…' : 'Add a comment…'} />
          {suggest && !replyTo && (proposed === null
            ? <button className="link" onClick={() => setProposed(suggest.original)}>Suggest an edit to the {suggest.field}</button>
            : <div><div className="muted">Your proposed {suggest.field} (the original is kept for comparison):</div>
                <textarea value={proposed} onChange={(e) => setProposed(e.target.value)} />
                <button className="link" onClick={() => setProposed(null)}>cancel suggestion</button></div>)}
          <div style={{ marginTop: 6 }}><button className="btn sm" disabled={!!busy || (!text.trim() && proposed === null)} onClick={send}>{replyTo ? 'Reply' : proposed !== null ? 'Send suggestion' : 'Comment'}</button></div>
        </div>
      )}
    </div>
  );
}
