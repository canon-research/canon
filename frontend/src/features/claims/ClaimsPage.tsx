import { useRef, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { AiMetaTag, Empty, useAction, useLoad } from '../ui';
import type { PageProps } from '../registry';
import { ClaimCheck, claimsApi } from './api';
import './claims.css';

const VERDICT_TEXT: Record<string, string> = {
  accurate: 'Accurate', partly: 'Partly supported', misleading: 'Misleading', unsupported: 'Not supported', unchecked: 'Cannot be checked',
};
const QUOTE_TEXT: Record<string, string> = {
  exact: 'Word for word in the held text', near: 'Close, but the words differ', missing: 'Not found in the held text', none: 'No quotation in the passage', unchecked: 'No held text to compare',
};

export default function ClaimsPage({ openReader }: PageProps) {
  const demo = useDemo();
  const { data: hist, err, reload } = useLoad(() => claimsApi.history(), []);
  const { data: caps } = useLoad(() => claimsApi.capabilities(), []);
  const { busy, err: aerr, run } = useAction();
  const [text, setText] = useState('');
  const [fn, setFn] = useState('');
  const [fromImage, setFromImage] = useState(false);
  const [sel, setSel] = useState<ClaimCheck | null>(null);
  const [msg, setMsg] = useState('');
  const file = useRef<HTMLInputElement>(null);
  const current = sel || hist?.[0] || null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const r = await run('check', () => claimsApi.check({ text, footnote: fn, source: fromImage ? 'image' : 'text' }));
    if (r) { setSel(r); reload(); }
  };
  const upload = async (f?: File) => {
    if (!f) return;
    setMsg('');
    const r = await run('read', () => claimsApi.transcribe(f));
    if (file.current) file.current.value = '';
    if (r) { setText(r.passage); setFn(r.footnote); setFromImage(true); setMsg('Transcribed from the image by AI. Check the text below against the screenshot before you check the claim.'); }
  };

  return (
    <div className="page wide cl-page">
      <div className="eyebrow">Re-read a claim</div>
      <h1>Did the source say that?</h1>
      <p className="muted">Paste a passage where someone else quotes or interprets an author, with its footnote. Canon finds the cited work and page in your library, compares the quotation word by word, and weighs the claim against what the page says.</p>
      <ErrorNote e={err || aerr} />
      <div className="cl-grid">
        <div>
          {!demo && (
            <form className="panel" onSubmit={submit}>
              <label>The passage (the sentence that quotes or interprets the author)
                <textarea value={text} onChange={(e) => { setText(e.target.value); setFromImage(false); }} placeholder={'Thornfield argues that “the commodification of land … was a deliberate political project”.[^1]'} />
              </label>
              <label>Its footnote
                <textarea className="short" value={fn} onChange={(e) => setFn(e.target.value)} placeholder={'Ada Thornfield, "Agrarian Origins of the Market Economy," Agrarian Review 3, no. 2 (1978): 43.'} />
              </label>
              <div className="row-inline">
                <button className="btn primary" disabled={!!busy || (!text.trim() && !fn.trim())}>{busy === 'check' ? 'Checking…' : 'Check the claim'}</button>
                <input ref={file} type="file" accept="image/png,image/jpeg" hidden onChange={(e) => upload(e.target.files?.[0])} />
                <button type="button" className="btn" disabled={!!busy || caps?.images === false} onClick={() => file.current?.click()}
                  title={caps?.images === false ? 'Needs Claude, or an Ollama vision model set in CANON_VISION_MODEL' : 'Upload a PNG or JPEG screenshot of the passage'}>
                  {busy === 'read' ? 'Reading…' : 'Upload a screenshot'}</button>
                {caps?.images === false && <span className="muted small">Screenshots need a model that can see images (Claude, or an Ollama vision model). Paste the text instead.</span>}
              </div>
              {msg && <div className="muted small" style={{ marginTop: 8 }}>{msg}</div>}
            </form>
          )}
          {current ? <Result c={current} openReader={openReader} onDelete={demo ? undefined : async () => { await run('del', () => claimsApi.remove(current.id)); setSel(null); reload(); }} /> : <Empty title="Nothing checked yet">Paste a passage and its footnote to start.</Empty>}
        </div>
        <div className="panel">
          <h3>History <span className="muted small">{hist?.length ?? 0} checks in this project</span></h3>
          {hist && hist.length === 0 && <div className="muted">No checks yet.</div>}
          <div className="cl-hist">{hist?.map((h) => (
            <button key={h.id} className={current?.id === h.id ? 'on' : ''} onClick={() => setSel(h)}>
              <span className="row-inline"><span className={'pill verdict-' + h.verdict}>{VERDICT_TEXT[h.verdict]}</span><AiMetaTag meta={h.ai} />{h.source === 'image' && <span className="tag">screenshot</span>}</span>
              <div className="t">{h.input_text || h.footnote}</div>
              <div className="muted small">{h.work ? `${h.work.thinker} · ${h.work.title}${h.printed_page ? `, p. ${h.printed_page}` : ''}` : 'cited work not held'}</div>
            </button>))}</div>
        </div>
      </div>
    </div>
  );
}

function Result({ c, openReader, onDelete }: { c: ClaimCheck; openReader: PageProps['openReader']; onDelete?: () => void }) {
  return (
    <div className="panel">
      <div className={'cl-verdict ' + c.verdict}>
        <span className="big">{VERDICT_TEXT[c.verdict]}</span><AiMetaTag meta={c.ai} />
        <span className="muted small">{c.ai.method === 'llm' ? 'weighed by an AI model, from the source page' : 'weighed by rules: quotation match and wording overlap with the page'}</span>
        <span className="spacer" />{onDelete && <button className="x" title="Delete this check" onClick={onDelete}>✕</button>}
      </div>
      <p>{c.explanation}</p>
      <dl className="cl-facts">
        <dt>Footnote reads</dt><dd>{c.parsed.author ? <>{c.parsed.author}{c.parsed.title ? `, “${c.parsed.title}”` : ''}{c.parsed.year ? ` (${c.parsed.year})` : ''}{c.parsed.page ? `, p. ${c.parsed.page}` : ''}</> : <span className="muted">no citation found in the footnote</span>}</dd>
        <dt>Held work</dt><dd>{c.work ? <>{c.work.thinker}: {c.work.title} ({c.work.year})</> : <span className="muted">{c.resolution.work || 'not held'}</span>}</dd>
        <dt>Cited page</dt><dd>{c.work && c.page ? <><button className="link" onClick={() => openReader({ workId: c.work!.id, page: c.page! })}>Open printed page {c.printed_page || c.page} in the reader</button> <span className="muted small">{c.resolution.page}</span></> : <span className="muted">{c.resolution.page || 'not located'}</span>}</dd>
        <dt>Quotation</dt><dd><b>{QUOTE_TEXT[c.quote_status]}</b>{c.similarity != null && c.quote_status !== 'exact' ? ` (${Math.round(c.similarity * 100)}% similar)` : ''}</dd>
      </dl>
      {c.quote && <div className="cl-quote">“{c.quote}”</div>}
      {c.quote_status === 'near' && c.diff.length > 0 && (
        <>
          <div className="eyebrow" style={{ margin: '10px 0 4px' }}>Word by word</div>
          <div className="cl-diff">{c.diff.map((d, i) => d.op === 'equal' ? <span key={i}>{d.quote} </span>
            : <span key={i}>{d.quote && <del title="In the claim, not in the source">{d.quote}</del>} {d.source && <ins title="In the source, not in the claim">{d.source}</ins>} </span>)}</div>
          <div className="muted small">Struck red: words in the claim that the source does not have. Green: words the source has instead or that the claim left out.</div>
        </>
      )}
      {c.source_excerpt && <><div className="eyebrow" style={{ margin: '12px 0 4px' }}>In the held text</div><div className="cl-quote">{c.source_excerpt}</div></>}
      <details style={{ marginTop: 10 }}><summary className="muted">The passage and footnote as checked</summary>
        <p>{c.input_text}</p>{c.footnote && <p className="muted">{c.footnote}</p>}</details>
    </div>
  );
}
