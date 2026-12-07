// Small shared pieces for feature pages.
import { useCallback, useEffect, useState } from 'react';
import type { AIMeta } from '../types';
import { projectsApi } from './projectsApi';
import { useDemo } from '../common';

/** Load data and reload on demand: const { data, err, loading, reload } = useLoad(() => api.x(), [deps]) */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const reload = useCallback(() => {
    setLoading(true);
    return fn().then((d) => { setData(d); setErr(null); }).catch(setErr).finally(() => setLoading(false));
  }, deps);
  useEffect(() => { reload(); }, [reload]);
  return { data, err, loading, reload, setData };
}

/** Run an action with a busy flag and an error slot. */
export function useAction() {
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState<unknown>(null);
  const run = async <T,>(label: string, fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(label); setErr(null);
    try { return await fn(); } catch (e) { setErr(e); return undefined; } finally { setBusy(''); }
  };
  return { busy, err, run, setErr };
}

/** "AI · claude-haiku-5-5 · $0.003" or "rule-based": how an answer was produced. */
export function AiMetaTag({ meta }: { meta?: AIMeta | null }) {
  if (!meta) return null;
  if (meta.method === 'heuristic') {
    return <span className="tag" title={meta.note || 'Computed by rules, without a language model.'}>rule-based</span>;
  }
  return (
    <span className="ai" title={`${meta.provider} · ${meta.model}${meta.note ? ' · ' + meta.note : ''}`}>
      AI · {meta.model}{meta.cost_usd > 0 ? ` · $${meta.cost_usd.toFixed(3)}` : ''}
    </span>
  );
}

export function StarButton({ entity, id, initial }: { entity: string; id: number; initial?: boolean }) {
  const demo = useDemo();
  const [on, setOn] = useState(!!initial);
  useEffect(() => setOn(!!initial), [initial]);
  return (
    <button className={'star' + (on ? ' on' : '')} disabled={demo} title={on ? 'Unstar' : 'Star'}
      onClick={(e) => { e.stopPropagation(); projectsApi.star(entity, id, !on).then(() => setOn(!on)); }}>
      {on ? '★' : '☆'}
    </button>
  );
}

export function SaveViewButton({ kind = 'view', state = {} }: { kind?: string; state?: Record<string, unknown> }) {
  const demo = useDemo();
  const [saved, setSaved] = useState(false);
  if (demo) return null;
  const save = async () => {
    const name = window.prompt('Name this view', document.title.replace(/ · Canon.*/, ''));
    if (!name) return;
    await projectsApi.saveView({ name, route: window.location.hash, kind, state });
    setSaved(true);
    window.dispatchEvent(new Event('canon:views'));
  };
  return <button className="btn sm" onClick={save}>{saved ? 'Saved ✓' : 'Save view'}</button>;
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return <div className="panel empty"><h3>{title}</h3>{children && <div className="muted">{children}</div>}</div>;
}

export function Bar({ value, max, color }: { value: number; max: number; color?: string }) {
  const w = max > 0 ? Math.max(2, Math.round((value / max) * 100)) : 0;
  return <span className="bar"><i style={{ width: `${w}%`, background: color || 'var(--accent)' }} /></span>;
}

export const fmtUsd = (n: number) => `$${n.toFixed(n < 1 ? 3 : 2)}`;
