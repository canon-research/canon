import { useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { useAction, useLoad } from '../ui';
import { download, ExportResult, memosApi, Style, ZoteroReport } from './api';

/** Export a memo or a hypothesis: Markdown, LaTeX (+ .bib), BibTeX, and Zotero (when it is configured). */
export default function ExportMenu({ kind, id }: { kind: 'memo' | 'hypothesis'; id: number }) {
  const demo = useDemo();
  const { data: opts } = useLoad(() => memosApi.options(), []);
  const [style, setStyle] = useState<Style>('chicago');
  const [collection, setCollection] = useState('Canon exports');
  const [zot, setZot] = useState<ZoteroReport | null>(null);
  const [msg, setMsg] = useState('');
  const { busy, err, run } = useAction();
  const fetcher = (f: string) => (kind === 'memo' ? memosApi.exportMemo(id, f, style) : memosApi.exportHypothesis(id, f, style));

  const get = async (f: string) => {
    const r: ExportResult | undefined = await run(f, () => fetcher(f));
    if (!r) return;
    download(r.filename, r.content, r.mime);
    if (r.bib) setTimeout(() => download(r.bib_filename || 'references.bib', r.bib!, 'application/x-bibtex'), 300);
    setMsg(`${r.filename}${r.bib ? ' and references.bib' : ''} downloaded: ${r.references} cited work${r.references === 1 ? '' : 's'}, ${opts?.styles.find((s) => s.key === style)?.label || style}.`);
  };
  const sendZotero = async () => {
    const r = await run('zotero', () => (kind === 'memo' ? memosApi.zoteroMemo(id, collection) : memosApi.zoteroHypothesis(id, collection)));
    if (r) setZot(r);
  };

  return (
    <div className="panel slim mm-export">
      <div className="row-inline">
        <b>Export</b>
        <label className="mm-inline">Citation style
          <select value={style} disabled={demo} onChange={(e) => setStyle(e.target.value as Style)}>
            {(opts?.styles || [{ key: 'chicago', label: 'Chicago author-date (17th ed.)' }]).map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
        </label>
        <button className="btn sm" disabled={!!busy} onClick={() => get('markdown')}>Markdown</button>
        <button className="btn sm" disabled={!!busy} onClick={() => get('latex')} title="A .tex file with \cite{key} and a references.bib">LaTeX + .bib</button>
        <button className="btn sm" disabled={!!busy} onClick={() => get('bibtex')} title="BibTeX of every work cited">BibTeX</button>
        {!demo && opts?.zotero && (
          <>
            <input value={collection} onChange={(e) => setCollection(e.target.value)} aria-label="Zotero collection" style={{ width: 150 }} />
            <button className="btn sm" disabled={!!busy} onClick={sendZotero} title="Add the cited works to this Zotero collection (each work once)">Send to Zotero</button>
          </>
        )}
        {!demo && opts && !opts.zotero && <span className="muted small" title="Set ZOTERO_API_KEY in Settings & integrations">Zotero not connected</span>}
      </div>
      {demo && <div className="muted small">The demo exports in Chicago style only.</div>}
      <ErrorNote e={err} />
      {msg && <div className="muted small">{msg}</div>}
      {zot && (
        <div className="muted small">
          Zotero collection {zot.collection_name}: {zot.exported} work{zot.exported === 1 ? '' : 's'} added, {zot.skipped_known} already there
          {zot.failed.length > 0 && `, ${zot.failed.length} failed (${zot.failed[0].message})`}.
        </div>
      )}
    </div>
  );
}
