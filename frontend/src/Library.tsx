import { useEffect, useState } from 'react';
import { api } from './api';
import type { IngestReport, ThinkerSummary } from './types';
import { KINDS } from './types';
import { ErrorNote, yearsLabel, useDemo } from './common';
import Welcome, { AiStrip } from './features/onboarding/Welcome';

export default function Library() {
  const demo = useDemo();
  const [thinkers, setThinkers] = useState<ThinkerSummary[] | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState('');
  const [report, setReport] = useState<IngestReport | null>(null);
  const [folder, setFolder] = useState('');
  const [name, setName] = useState('');
  const [files, setFiles] = useState<FileList | null>(null);
  const [title, setTitle] = useState('');
  const [year, setYear] = useState('');
  const [kind, setKind] = useState('article');

  const load = () => api.thinkers().then(setThinkers).catch(setErr);
  useEffect(() => { load(); }, []);

  const run = async (label: string, fn: () => Promise<IngestReport>) => {
    setBusy(label); setErr(null); setReport(null);
    try { setReport(await fn()); await load(); } catch (e) { setErr(e); }
    setBusy('');
  };

  const upload = (e: React.FormEvent) => {
    e.preventDefault();
    if (!files || !files.length || !name.trim()) return;
    const fd = new FormData();
    fd.append('thinker', name.trim());
    Array.from(files).forEach((f) => fd.append('files', f));
    if (files.length === 1) { if (title) fd.append('title', title); if (year) fd.append('year', year); fd.append('kind', kind); }
    run('upload', () => api.ingestUpload(fd));
  };

  const empty = thinkers !== null && thinkers.length === 0;
  const [manual, setManual] = useState(false);
  if (empty && !demo && !manual) return <div className="page"><Welcome onDone={() => { setManual(true); load(); }} /></div>;

  return (
    <div className="page">
      <div className="eyebrow">Library</div>
      <h1>Thinkers</h1>
      {!demo && <AiStrip />}
      <ErrorNote e={err} />
      {thinkers === null && !err && <p className="muted">Loading…</p>}

      {empty && !demo && (
        <div className="panel empty">
          <h3>No texts yet</h3>
          <p className="muted">Load the bundled sample corpus to explore a citation universe, or add your own texts below.</p>
          <button className="btn primary" disabled={!!busy} onClick={() => run('sample', api.ingestSample)}>
            {busy === 'sample' ? 'Loading…' : 'Load sample corpus'}
          </button>
        </div>
      )}

      {thinkers && thinkers.length > 0 && (
        <div className="cards">
          {thinkers.map((t) => (
            <a key={t.id} className="card" href={`#/thinker/${t.id}/universe`}>
              <div className="card-name">{t.name}</div>
              <div className="card-stats">
                <span><b>{t.works}</b> works</span><span><b>{t.events.toLocaleString()}</b> events</span><span><b>{t.persons.toLocaleString()}</b> persons</span>
              </div>
              <div className="muted">{yearsLabel(t.year_from, t.year_to) || '—'}</div>
            </a>
          ))}
        </div>
      )}

      {report && (
        <div className="panel ok">
          Ingested: {report.thinkers} thinker(s), {report.works_added} texts added, {report.works_skipped} skipped, {report.events} citation events.
          {report.errors.length > 0 && <ul>{report.errors.map((x, i) => <li key={i} className="red-t">{x}</li>)}</ul>}
        </div>
      )}

      {!demo && <div className="two-col">
        <form className="panel" onSubmit={upload}>
          <h3>Upload texts</h3>
          <label>Thinker<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Surname, Given" required /></label>
          <label>Files (.pdf .txt .md)<input type="file" multiple accept=".pdf,.txt,.md" onChange={(e) => setFiles(e.target.files)} required /></label>
          {files && files.length === 1 && (
            <div className="row">
              <label>Title<input value={title} onChange={(e) => setTitle(e.target.value)} /></label>
              <label>Year<input value={year} onChange={(e) => setYear(e.target.value)} style={{ width: 70 }} /></label>
              <label>Kind<select value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></label>
            </div>
          )}
          <button className="btn primary" disabled={!!busy}>{busy === 'upload' ? 'Uploading…' : 'Upload and extract'}</button>
        </form>
        <form className="panel" onSubmit={(e) => { e.preventDefault(); if (folder.trim()) run('folder', () => api.ingestFolder(folder.trim())); }}>
          <h3>Ingest folder</h3>
          <label>Path on the server<input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="/data/corpus" /></label>
          <button className="btn" disabled={!!busy}>{busy === 'folder' ? 'Ingesting…' : 'Ingest folder'}</button>
          {!empty && <><hr /><button type="button" className="btn" disabled={!!busy} onClick={() => run('sample', api.ingestSample)}>Load sample corpus</button></>}
        </form>
      </div>}
    </div>
  );
}
