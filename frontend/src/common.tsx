import { createContext, useContext, useEffect, useState } from 'react';

/** True when the backend runs in public read-only demo mode (CANON_DEMO=1). */
export const DemoContext = createContext(false);
export const useDemo = () => useContext(DemoContext);

export const REPO_URL: string = import.meta.env.VITE_REPO_URL || 'https://github.com/canon-research/canon';

export function useHash(): string {
  const [h, setH] = useState(window.location.hash || '#/');
  useEffect(() => {
    const f = () => setH(window.location.hash || '#/');
    window.addEventListener('hashchange', f);
    return () => window.removeEventListener('hashchange', f);
  }, []);
  return h;
}

export function AiTag({ title }: { title?: string }) {
  return <span className="ai" title={title || 'Machine-extracted (rules / AI). Verify against the text.'}>AI</span>;
}

export function ConfPill({ c }: { c: number }) {
  const cls = c >= 0.8 ? 'green' : c >= 0.6 ? 'amber' : 'red';
  return <span className={`pill ${cls}`} title="Extraction confidence">{c.toFixed(2)}</span>;
}

export function Chip({ label, count, on, onClick }: { label: string; count?: number; on: boolean; onClick?: () => void }) {
  return (
    <button className={'chip' + (on ? ' on' : '')} onClick={onClick} disabled={!onClick}>
      {label}{count !== undefined && <span className="n">{count.toLocaleString()}</span>}
    </button>
  );
}

export function ErrorNote({ e }: { e: unknown }) {
  if (!e) return null;
  return <div className="error">{e instanceof Error ? e.message : String(e)}</div>;
}

export function yearsLabel(a: number | null, b: number | null): string {
  if (a == null && b == null) return '';
  if (a === b || b == null) return String(a);
  if (a == null) return String(b);
  return `${a}–${b}`;
}

export interface ReaderTarget { workId: number; page: number }
