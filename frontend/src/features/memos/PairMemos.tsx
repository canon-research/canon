import './memos.css';
import { ErrorNote, useDemo } from '../../common';
import { fmtUsd, useAction, useLoad } from '../ui';
import { Markdown } from './markdown';
import { KIND_LABEL, memosApi, shortDate } from './api';

/** The "Memos" tab of a pair of thinkers: the pair memo (versioned) and any memos attached to the pair.
 *  Mount it in a pair-universe page with <PairMemos a={thinkerA} b={thinkerB} />. */
export default function PairMemos({ a, b }: { a: number; b: number }) {
  const demo = useDemo();
  const key = `${Math.min(a, b)}-${Math.max(a, b)}`;
  const { data: memos, reload, err } = useLoad(() => memosApi.list(), []);
  const mine = (memos || []).filter((m) => m.attachments.some((x) => x.entity === 'pair' && x.id === key));
  const pair = mine.find((m) => m.generator === 'pair_memo');
  const { data: full, reload: reloadFull } = useLoad(() => (pair ? memosApi.get(pair.id) : Promise.resolve(null)), [pair?.id, pair?.updated_at]);
  const { busy, err: aerr, run } = useAction();
  const make = async () => { if (await run('g', () => memosApi.pairMemo(a, b))) { await reload(); reloadFull(); } };
  return (
    <div className="panel">
      <ErrorNote e={err || aerr} />
      <div className="row-inline">
        <h3 style={{ margin: 0 }}>Pair memo</h3>
        {full && <span className="muted small">{full.versions} version{full.versions === 1 ? '' : 's'} · {full.ai_generated ? `AI · ${full.ai_model} · ${fmtUsd(full.cost_usd)}` : 'rule-based'} · {shortDate(full.updated_at)}</span>}
        <span className="spacer" />
        {full && <a className="btn sm" href={`#/memos/${full.id}`}>Open and edit</a>}
        {!demo && <button className="btn sm primary" disabled={!!busy} onClick={make}>{full ? 'Write a new version' : 'Write the pair memo'}</button>}
      </div>
      {full ? <Markdown text={full.body} refs={full.refs} /> : <p className="muted">No pair memo yet. It lists the people and works both thinkers cite and those only one of them cites, computed from the citation events.</p>}
      {mine.filter((m) => m !== pair).map((m) => <div key={m.id}><a href={`#/memos/${m.id}`}>{m.title}</a> <span className="tag">{KIND_LABEL[m.kind]}</span></div>)}
    </div>
  );
}
