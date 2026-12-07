import { useEffect, useRef, useState } from 'react';
import { ErrorNote, useDemo } from '../common';
import { api } from '../api';
import type { ThinkerSummary } from '../types';
import { Project, projectsApi } from './projectsApi';
import { useProject } from './project';
import { useAction, useLoad } from './ui';
import type { PageProps } from './registry';

function download(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

export default function ProjectsPage({ query }: PageProps) {
  const demo = useDemo();
  const { project: current, switchTo, refresh } = useProject();
  const [showArchived, setShowArchived] = useState(false);
  const { data: projects, err, reload } = useLoad(() => projectsApi.list(showArchived), [showArchived]);
  const { data: all } = useLoad<ThinkerSummary[]>(() => api.allThinkers(), []);
  const { busy, err: aerr, run } = useAction();
  const [creating, setCreating] = useState(query.get('new') === '1');
  const [name, setName] = useState('');
  const [desc, setDesc] = useState('');
  const [pick, setPick] = useState<number[]>([]);
  const [msg, setMsg] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (query.get('new') === '1') setCreating(true); }, [query]);

  const after = async () => { await reload(); await refresh(); };
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const p = await run('create', () => projectsApi.create({ name, description: desc, thinker_ids: pick }));
    if (p) switchTo(p.id);
  };
  const patch = (p: Project, body: Partial<Project>) => run('patch', () => projectsApi.patch(p.id, body)).then(after);
  const rename = (p: Project) => { const n = window.prompt('Rename project', p.name); if (n && n.trim()) patch(p, { name: n.trim() }); };
  const remove = async (p: Project) => {
    if (!window.confirm(`Delete "${p.name}"? Its schools, hypotheses, memos and views are deleted. Held texts stay in your library.`)) return;
    await run('delete', () => projectsApi.remove(p.id)); after();
  };
  const dup = async (p: Project) => { const r = await run('dup', () => projectsApi.duplicate(p.id)); if (r) { setMsg(`Duplicated as "${r.project.name}".`); after(); } };
  const exp = async (p: Project) => {
    const corpus = window.confirm('Include the full texts, so the project opens on another computer? (OK = include texts, Cancel = project data only)');
    const d = await run('export', () => projectsApi.exportData(p.id, corpus));
    if (d) download(`${p.name.replace(/[^\w-]+/g, '-').toLowerCase()}.canon.json`, d);
  };
  const imp = async (f: File) => {
    const data = JSON.parse(await f.text());
    const r = await run('import', () => projectsApi.importData(data));
    if (r) {
      setMsg(`Imported "${r.project.name}": ${r.report.works_added} texts added, ${r.report.events} citation events.` +
        (r.report.missing_thinkers.length ? ` Missing thinkers: ${r.report.missing_thinkers.join(', ')}.` : '') +
        (r.report.warnings.length ? ' ' + r.report.warnings.join(' ') : ''));
      after();
    }
  };

  return (
    <div className="page">
      <div className="eyebrow">Workspace</div>
      <h1>Projects</h1>
      <p className="muted">A project gathers the thinkers you study together, with its own schools, hypotheses, memos, saved views and review queue. Held texts are shared: a thinker can sit in several projects.</p>
      <ErrorNote e={err || aerr} />
      {msg && <div className="panel ok slim">{msg}</div>}
      {!demo && (
        <div className="actions" style={{ margin: '12px 0' }}>
          <button className="btn primary" onClick={() => setCreating(!creating)}>＋ New project</button>
          <button className="btn" onClick={() => fileRef.current?.click()} disabled={!!busy}>{busy === 'import' ? 'Importing…' : 'Import a project…'}</button>
          <input ref={fileRef} type="file" accept=".json" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) imp(f); e.target.value = ''; }} />
          <span className="spacer" />
          <label className="inline"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> show archived</label>
        </div>
      )}
      {creating && !demo && (
        <form className="panel" onSubmit={create}>
          <h3>New project</h3>
          <label>Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Brenner and the regulation school" required autoFocus /></label>
          <label>What is it about? (optional)<input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="The question this project works on" /></label>
          {all && all.length > 0 && (
            <div>
              <div className="muted small">Start with thinkers you already hold (you can add texts later):</div>
              <div className="chiprow">
                {all.map((t) => (
                  <button type="button" key={t.id} className={'chip' + (pick.includes(t.id) ? ' on' : '')}
                    onClick={() => setPick(pick.includes(t.id) ? pick.filter((x) => x !== t.id) : [...pick, t.id])}>{t.name}</button>
                ))}
              </div>
            </div>
          )}
          <button className="btn primary" disabled={!!busy || !name.trim()}>{busy === 'create' ? 'Creating…' : 'Create and open'}</button>
        </form>
      )}
      <div className="cards">
        {(projects || []).map((p) => (
          <div key={p.id} className={'card project-card' + (p.id === current?.id ? ' current' : '') + (p.archived ? ' archived' : '')}>
            <div className="row" style={{ alignItems: 'center' }}>
              <i className="dot" style={{ background: p.color }} />
              <button className="link-plain card-name" onClick={() => switchTo(p.id)}>{p.name}</button>
              <span className="spacer" />
              {!demo && <button className={'star' + (p.starred ? ' on' : '')} onClick={() => patch(p, { starred: !p.starred })}>{p.starred ? '★' : '☆'}</button>}
            </div>
            {p.description && <div className="muted small">{p.description}</div>}
            <div className="card-stats"><span><b>{p.thinkers}</b> thinkers</span><span><b>{p.works}</b> texts</span>{p.autopilot && <span className="tag">Autopilot on</span>}</div>
            <div className="muted small">{p.is_default ? 'Default project · ' : ''}{p.id === current?.id ? 'open now' : `updated ${p.updated_at?.slice(0, 10) || ''}`}{p.archived ? ' · archived' : ''}</div>
            {!demo && (
              <div className="actions" style={{ marginTop: 8 }}>
                {p.id !== current?.id && <button className="btn sm" onClick={() => switchTo(p.id)}>Open</button>}
                <button className="btn sm" onClick={() => rename(p)}>Rename</button>
                <button className="btn sm" onClick={() => dup(p)}>Duplicate</button>
                <button className="btn sm" onClick={() => exp(p)}>Export</button>
                {!p.is_default && <button className="btn sm" onClick={() => patch(p, { archived: !p.archived })}>{p.archived ? 'Unarchive' : 'Archive'}</button>}
                {!p.is_default && !p.archived && <button className="btn sm" onClick={() => patch(p, { is_default: true })}>Make default</button>}
                {!p.is_default && <button className="btn sm no" onClick={() => remove(p)}>Delete</button>}
              </div>
            )}
          </div>
        ))}
      </div>
      {current && <ProjectThinkers />}
    </div>
  );
}

function ProjectThinkers() {
  const demo = useDemo();
  const { project, refresh } = useProject();
  const { data: mine, reload } = useLoad(() => api.thinkers(), [project?.id]);
  const { data: avail, reload: reloadAvail } = useLoad(() => (project && !demo ? projectsApi.available(project.id) : Promise.resolve([])), [project?.id]);
  if (!project) return null;
  const change = async (fn: () => Promise<unknown>) => { await fn(); reload(); reloadAvail(); refresh(); };
  return (
    <div className="panel">
      <h3>Thinkers in “{project.name}”</h3>
      <div className="chiprow">
        {(mine || []).map((t) => (
          <span key={t.id} className="chip on">{t.name}{!demo && <button className="x" title="Remove from this project (texts stay in the library)" onClick={() => change(() => projectsApi.removeThinker(project.id, t.id))}>×</button>}</span>
        ))}
        {mine && mine.length === 0 && <span className="muted">None yet. Add texts in the Library, or add thinkers you already hold:</span>}
      </div>
      {!demo && avail && avail.length > 0 && (
        <div className="chiprow"><span className="rowlabel">Add</span>
          {avail.map((t) => <button key={t.id} className="chip" onClick={() => change(() => projectsApi.addThinker(project.id, t.id))}>＋ {t.name}</button>)}
        </div>
      )}
    </div>
  );
}
