import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { storedProjectId, storeProjectId } from '../api';
import { Project, projectsApi } from './projectsApi';

interface Ctx { project: Project | null; projects: Project[]; refresh: () => Promise<void>; switchTo: (id: number) => void }
const ProjectContext = createContext<Ctx>({ project: null, projects: [], refresh: async () => {}, switchTo: () => {} });
export const useProject = () => useContext(ProjectContext);

export function ProjectProvider({ children }: { children: React.ReactNode }) {
  const [project, setProject] = useState<Project | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const refresh = useCallback(async () => {
    try {
      const [cur, all] = await Promise.all([projectsApi.current(), projectsApi.list()]);
      setProject(cur); setProjects(all);
      if (String(cur.id) !== storedProjectId()) storeProjectId(cur.id);
    } catch { /* backend not up yet: the pages show their own errors */ }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);
  // Everything on screen belongs to one project, so switching reloads the app in the new one.
  const switchTo = (id: number) => { storeProjectId(id); window.location.hash = '#/'; window.location.reload(); };
  return <ProjectContext.Provider value={{ project, projects, refresh, switchTo }}>{children}</ProjectContext.Provider>;
}

export function ProjectSwitcher() {
  const { project, projects, switchTo } = useProject();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const f = () => setOpen(false);
    window.addEventListener('click', f);
    return () => window.removeEventListener('click', f);
  }, [open]);
  return (
    <div className="pswitch" onClick={(e) => e.stopPropagation()}>
      <button className="pswitch-btn" onClick={() => setOpen(!open)} title="Switch project">
        <i style={{ background: project?.color || 'var(--accent)' }} />
        <span className="pswitch-name">{project?.name || 'Project'}</span>
        <span className="muted">▾</span>
      </button>
      {open && (
        <div className="pswitch-menu">
          <div className="eyebrow pad-s">Projects</div>
          {projects.map((p) => (
            <button key={p.id} className={'pswitch-item' + (p.id === project?.id ? ' on' : '')} onClick={() => switchTo(p.id)}>
              <i style={{ background: p.color }} />
              <span className="spacer">{p.name}</span>
              {p.starred && <span title="Starred">★</span>}
              <span className="muted small">{p.thinkers}</span>
            </button>
          ))}
          <hr />
          <a className="pswitch-item" href="#/projects?new=1" onClick={() => setOpen(false)}>＋ New project…</a>
          <a className="pswitch-item" href="#/projects" onClick={() => setOpen(false)}>Manage projects</a>
        </div>
      )}
    </div>
  );
}
