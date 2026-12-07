import { useEffect, useRef, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { useAction } from '../ui';
import { semApi } from './api';
import type { Highlight, IndexStatus, ModelInfo } from './types';
import './semantic.css';

/** The passage with its best-matching sentence marked. */
export function Highlighted({ text, hl }: { text: string; hl?: Highlight }) {
  if (!hl || hl.end <= hl.start) return <>{text}</>;
  const i = text.indexOf(hl.sentence);
  const [s, e] = i >= 0 ? [i, i + hl.sentence.length] : [hl.start, hl.end];
  return <>{text.slice(0, s)}<mark>{text.slice(s, e)}</mark>{text.slice(e)}</>;
}

export function ModelNote({ info }: { info?: ModelInfo | null }) {
  if (!info) return null;
  return (
    <>
      <span title="The embedding model that makes the vectors behind every number on this page">
        Embedding model: <b>{info.model}</b>{info.semantic ? ' (semantic)' : ' (built-in lexical)'}
      </span>
      {info.note && <div className="sem-note">{info.note} Scores here reflect shared wording more than shared meaning.</div>}
    </>
  );
}

/** Index status line with the build button (hidden in the demo). */
export function IndexBar({ onBuilt, status }: { onBuilt: () => void; status: IndexStatus | null }) {
  const demo = useDemo();
  const { busy, err, run } = useAction();
  const [live, setLive] = useState<IndexStatus | null>(null);
  const timer = useRef<number>();
  useEffect(() => () => window.clearInterval(timer.current), []);
  const build = async () => {
    timer.current = window.setInterval(() => semApi.status().then(setLive).catch(() => {}), 700);
    await run('index', () => semApi.buildIndex());
    window.clearInterval(timer.current);
    setLive(null);
    onBuilt();
  };
  const st = live || status;
  const k = st?.kinds;
  const row = (label: string, c?: { total: number; indexed: number }) => c && (
    <span title={`${c.indexed} of ${c.total} ${label} have a vector in this model`}>
      {label} <b>{c.indexed}/{c.total}</b> <span className="sem-bar"><i style={{ width: `${c.total ? (100 * c.indexed) / c.total : 100}%` }} /></span>
    </span>
  );
  return (
    <div>
      <div className="sem-index">
        <ModelNote info={st?.info} />
        {row('passages', k?.passage)}{row('pages', k?.chunk)}{row('works', k?.work)}{row('thinker voices', k?.thinker)}
        {!demo && <button className="btn sm" disabled={!!busy} onClick={build}>{busy ? 'Indexing…' : st && !st.ready ? `Index ${st.missing} missing` : 'Refresh index'}</button>}
      </div>
      <ErrorNote e={err} />
    </div>
  );
}
