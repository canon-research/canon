import { useEffect, useState } from 'react';
import { engagementApi } from './api';
import type { PeopleMap, PersonInfo, Schema } from './types';
import './engagement.css';

const DEEP = [158, 205, 255], SHALLOW = [48, 78, 120];
const mix = (t: number) => '#' + DEEP.map((d, i) => Math.round(d + (SHALLOW[i] - d) * t).toString(16).padStart(2, '0')).join('');

/** Blue ramp, deepest engagement lightest; "not assessed" has no fill. */
export function depthColor(schema: Schema | null | undefined, key: string): string {
  const levels = (schema?.depths || []).filter((d) => d.key !== 'not_assessed');
  const i = levels.findIndex((d) => d.key === key);
  if (i < 0) return 'transparent';
  return mix(levels.length > 1 ? i / (levels.length - 1) : 0);
}

export const NA = 'not_assessed';

export function depthWeight(schema: Schema | null | undefined, key: string): number {
  return schema?.depths.find((d) => d.key === key)?.weight ?? 0;
}

/** Fetches the per-person engagement map for a thinker (and refetches after any change made in the app). */
export function usePeopleMap(thinkerId: number | undefined): PeopleMap | null {
  const [data, setData] = useState<PeopleMap | null>(null);
  const [v, setV] = useState(0);
  useEffect(() => {
    const f = () => setV((x) => x + 1);
    window.addEventListener('canon:engagement', f);
    return () => window.removeEventListener('canon:engagement', f);
  }, []);
  useEffect(() => {
    if (!thinkerId) { setData(null); return; }
    let live = true;
    engagementApi.people(thinkerId).then((d) => live && setData(d)).catch(() => live && setData(null));
    return () => { live = false; };
  }, [thinkerId, v]);
  return data;
}
export const notifyEngagement = () => window.dispatchEvent(new Event('canon:engagement'));

export function MethodTag({ method, model, status }: { method?: string | null; model?: string; status?: string | null }) {
  if (status === 'human' || method === 'human') return <span className="tag human" title="Set by a person. Re-runs never overwrite it.">human</span>;
  if (method === 'llm') return <span className="ai" title={`Judged by a language model${model ? ` (${model})` : ''}. Check the passages.`}>AI</span>;
  if (method === 'rules') return <span className="tag" title="Judged by rules from counts, placement and cue words, with no language model.">rule-based</span>;
  return null;
}

export function DepthBadge({ schema, depth, label, info, method, status, model, showMethod = true }: {
  schema: Schema | null | undefined; depth: string; label?: string; info?: Pick<PersonInfo, 'rationale' | 'summary'> | null;
  method?: string | null; status?: string | null; model?: string; showMethod?: boolean;
}) {
  const name = label || schema?.depths.find((d) => d.key === depth)?.label || depth.replace('_', ' ');
  const na = depth === NA;
  const tip = info ? [info.summary, info.rationale].filter(Boolean).join('\n') : na ? 'No judgment yet. Run the classifier on the Engagement tab.' : '';
  return (
    <span className="depth-wrap" title={tip}>
      <span className={'depth' + (na ? ' na' : '')}><i style={{ background: depthColor(schema, depth), borderColor: na ? undefined : depthColor(schema, depth) }} />{name}</span>
      {showMethod && !na && <MethodTag method={method} status={status} model={model} />}
    </span>
  );
}

export function RelationTags({ relations }: { relations: { name: string; count?: number }[] }) {
  if (!relations.length) return null;
  return <span className="rels">{relations.map((r) => <span key={r.name} className="rel">{r.name}{r.count ? <b>{r.count}</b> : null}</span>)}</span>;
}
