// First-run guide: from an empty project to a first citation universe in a couple of minutes, no setup needed.
import { useEffect, useRef, useState } from 'react';
import { api } from '../../api';
import { ErrorNote } from '../../common';
import type { AIStatus, IngestReport } from '../../types';
import { useProject } from '../project';
import './onboarding.css';

const ACCEPT = '.pdf,.txt,.md';

/** Open the named thinker (one just uploaded), else the project's most-cited one. */
async function openFirstThinker(name?: string) {
  const ts = await api.thinkers();
  const key = name ? name.split(',')[0].trim().toLowerCase() : '';
  const t = (key && ts.find((x) => x.name.toLowerCase().startsWith(key))) || [...ts].sort((a, b) => b.events - a.events)[0];
  if (t) window.location.hash = `#/thinker/${t.id}/universe`;
}

export function AiStrip() {
  const [st, setSt] = useState<AIStatus | null>(null);
  useEffect(() => { api.aiStatus().then(setSt).catch(() => {}); }, []);
  if (!st) return null;
  return (
    <div className="ob-ai">
      {st.available ? (
        <span><b>AI on:</b> {st.provider} · {st.model}{st.free ? ' (free, runs locally)' : ' (paid per use; every run shows its cost)'}. AI steps always ask before changing your data.</span>
      ) : (
        <span><b>AI is optional.</b> Everything works with Canon&apos;s built-in rules. For AI judgments, connect Claude (an API key) in <a href="#/integrations">Settings</a>, or just run a free local model with Ollama and Canon will find it.</span>
      )}
    </div>
  );
}

export default function Welcome({ onDone }: { onDone: () => void }) {
  const { project } = useProject();
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState<unknown>(null);
  const [name, setName] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [report, setReport] = useState<IngestReport | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const sample = async () => {
    setBusy('sample'); setErr(null);
    try { await api.ingestSample(); onDone(); await openFirstThinker(); } catch (e) { setErr(e); }
    setBusy('');
  };
  const upload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files.length || !name.trim()) return;
    setBusy('upload'); setErr(null);
    const fd = new FormData();
    fd.append('thinker', name.trim());
    files.forEach((f) => fd.append('files', f));
    try {
      const r = await api.ingestUpload(fd);
      setReport(r);
      if (r.works_added > 0) { onDone(); await openFirstThinker(name); }
    } catch (x) { setErr(x); }
    setBusy('');
  };
  const addFiles = (list: FileList | null) => {
    if (!list) return;
    const ok = Array.from(list).filter((f) => /\.(pdf|txt|md)$/i.test(f.name));
    setFiles((prev) => [...prev, ...ok.filter((f) => !prev.some((p) => p.name === f.name && p.size === f.size))]);
  };

  return (
    <div className="ob">
      <div className="eyebrow">Getting started{project ? ` · ${project.name}` : ''}</div>
      <h1>See whom an author cites, where, and how</h1>
      <p className="muted ob-lead">Give Canon an author&apos;s books and articles. It finds every citation, builds a ledger you can check for each person cited, and draws the author&apos;s citation universe. Everything stays on this computer.</p>
      <ErrorNote e={err} />
      <div className="ob-grid">
        <div className="panel ob-card">
          <div className="ob-step">1</div>
          <h3>Try it with the sample library</h3>
          <p className="muted">Four fictional scholars of land, credit and the state: 19 texts, about 380 citations. A good way to see every feature in a minute.</p>
          <button className="btn primary" disabled={!!busy} onClick={sample}>{busy === 'sample' ? 'Loading the sample…' : 'Load the sample and open it'}</button>
        </div>
        <form className="panel ob-card" onSubmit={upload}>
          <div className="ob-step">2</div>
          <h3>Add an author you study</h3>
          <label>Author&apos;s name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Surname, Given name" /></label>
          <div className={'ob-drop' + (drag ? ' on' : '')} onClick={() => input.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(e.dataTransfer.files); }}>
            {files.length ? <span><b>{files.length}</b> file{files.length === 1 ? '' : 's'}: {files.slice(0, 3).map((f) => f.name).join(', ')}{files.length > 3 ? '…' : ''}</span>
              : <span>Drop their PDFs or text files here, or click to choose</span>}
            <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(e) => addFiles(e.target.files)} />
          </div>
          <div className="muted small">PDFs with a text layer, .txt or .md. A file name like <code>1944-the-great-transformation.pdf</code> gives Canon the year and title.</div>
          <button className="btn primary" disabled={!!busy || !files.length || !name.trim()}>{busy === 'upload' ? `Reading ${files.length} file${files.length === 1 ? '' : 's'}…` : 'Add and draw the universe'}</button>
          {report && report.errors.length > 0 && <ul className="small">{report.errors.map((x, i) => <li key={i} className="red-t">{x}</li>)}</ul>}
        </form>
        <div className="panel ob-card">
          <div className="ob-step">3</div>
          <h3>Bring what you already have</h3>
          <p className="muted">Import from Zotero, point Canon at a folder with one sub-folder per author, or find open-access papers by title or DOI.</p>
          <div className="actions">
            <a className="btn" href="#/integrations">Connect Zotero</a>
            <a className="btn" href="#/discover">Find papers</a>
            <button type="button" className="btn" onClick={onDone}>Use a folder…</button>
          </div>
        </div>
      </div>
      <AiStrip />
      <div className="ob-next muted small">
        After that: open an author&apos;s <b>Engagement</b> tab to see how deeply they use each source, <b>Compare thinkers</b> for shared universes, <b>Schools</b> and <b>Secondary literature</b> to map the field, and <b>Hypotheses</b> to test claims against the texts. Press <kbd>/</kbd> anywhere to search.
      </div>
    </div>
  );
}
