import { useEffect, useRef, useState } from 'react';
import { useHash, ReaderTarget, DemoContext, REPO_URL } from './common';
import { api } from './api';
import ThinkerPage from './ThinkerPage';
import Reader from './Reader';
import { ProjectProvider, ProjectSwitcher } from './features/project';
import { ROUTES, SECTIONS } from './features/registry';
import { projectsApi, SavedView } from './features/projectsApi';

function Sidebar({ route, demo }: { route: string; demo: boolean }) {
  const [views, setViews] = useState<SavedView[]>([]);
  const [pending, setPending] = useState(0);
  useEffect(() => {
    const load = () => {
      projectsApi.views().then(setViews).catch(() => {});
      projectsApi.queue('pending').then((q) => setPending(q.counts.pending || 0)).catch(() => {});
    };
    load();
    window.addEventListener('canon:views', load);
    return () => window.removeEventListener('canon:views', load);
  }, [route]);
  return (
    <aside className="sidebar">
      <ProjectSwitcher />
      {SECTIONS.map(([sec, label]) => {
        const items = ROUTES.filter((r) => r.section === sec && !(demo && r.hideInDemo));
        if (!items.length) return null;
        return (
          <div key={sec} className="side-sec">
            <div className="eyebrow">{label}</div>
            {items.map((r) => (
              <a key={r.path} href={`#/${r.path}`} className={route === r.path || (r.path === 'library' && route === 'thinker') ? 'active' : ''}>
                {r.label}{r.path === 'queue' && pending > 0 && <span className="count">{pending}</span>}
              </a>
            ))}
          </div>
        );
      })}
      {views.length > 0 && (
        <div className="side-sec">
          <div className="eyebrow">Saved views</div>
          {views.slice(0, 12).map((v) => <a key={v.id} href={v.route.startsWith('#/') ? v.route : '#/'} title={v.kind}>{v.starred ? '★ ' : ''}{v.name}</a>)}
        </div>
      )}
    </aside>
  );
}

export default function App() {
  const hash = useHash();
  const [reader, setReader] = useState<ReaderTarget | null>(null);
  const [q, setQ] = useState('');
  const [demo, setDemo] = useState(false);
  useEffect(() => { api.meta().then((m) => setDemo(!!m.demo)).catch(() => {}); }, []);
  const inputRef = useRef<HTMLInputElement>(null);

  const [path, query] = hash.slice(1).split('?');
  const seg = path.split('/').filter(Boolean);
  const route = seg[0] || 'library';
  const params = new URLSearchParams(query || '');

  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      const typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable);
      if (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey) { e.preventDefault(); inputRef.current?.focus(); }
    };
    window.addEventListener('keydown', f);
    return () => window.removeEventListener('keydown', f);
  }, []);

  const go = (e: React.FormEvent) => {
    e.preventDefault();
    window.location.hash = `#/search?q=${encodeURIComponent(q)}`;
    inputRef.current?.blur();
  };

  let body;
  const def = ROUTES.find((r) => r.path === route && !(demo && r.hideInDemo));
  if (route === 'thinker') body = <ThinkerPage id={Number(seg[1])} tab={seg[2] || 'universe'} openReader={setReader} />;
  else if (def) { const C = def.component; body = <C seg={seg} query={params} openReader={setReader} />; }
  else { const C = ROUTES[0].component; body = <C seg={seg} query={params} openReader={setReader} />; }

  return (
    <DemoContext.Provider value={demo}>
      <ProjectProvider>
        {demo && (
          <div className="demo-banner" role="note">
            Read-only demo with a fictional sample corpus — <a href={`${REPO_URL}#install`} target="_blank" rel="noreferrer">Install Canon</a> to use your own papers
          </div>
        )}
        <header className="topbar">
          <a className="wordmark" href="#/">Canon Research</a>
          <span className="spacer" />
          <form className="topsearch" onSubmit={go}>
            <input ref={inputRef} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search the texts…" />
            <kbd>/</kbd>
          </form>
        </header>
        <div className="shell">
          <Sidebar route={route} demo={demo} />
          <main>{body}</main>
        </div>
        {reader && <Reader target={reader} onClose={() => setReader(null)} onPage={(p) => setReader({ ...reader, page: p })} />}
      </ProjectProvider>
    </DemoContext.Provider>
  );
}
