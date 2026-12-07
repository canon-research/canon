import { req } from '../../api';
import type * as S from './types';

function searchQuery(p: S.SearchParams): string {
  if (p.preset) return `preset=${encodeURIComponent(p.preset)}`;  // fixed, file-safe query: the static demo can answer it
  const u = new URLSearchParams();
  if (p.q) u.set('q', p.q);
  if (p.anchor) { u.set('anchor', String(p.anchor)); u.set('weight', String(p.weight ?? 0.35)); }
  if (p.thinkers?.length) u.set('thinkers', p.thinkers.join(','));
  if (p.yearFrom) u.set('year_from', p.yearFrom);
  if (p.yearTo) u.set('year_to', p.yearTo);
  if (p.kinds?.length) u.set('kinds', p.kinds.join(','));
  return u.toString();
}

export const semApi = {
  status: () => req<S.IndexStatus>('GET', '/semantic/status'),
  buildIndex: () => req<S.IndexReport>('POST', '/semantic/index'),
  presets: () => req<{ presets: S.Preset[]; model: S.ModelInfo }>('GET', '/semantic/presets'),
  search: (p: S.SearchParams) => req<S.SearchRes>('GET', `/semantic/search?${searchQuery(p)}`),
  similar: (id: number) => req<S.SimilarRes>('GET', `/semantic/passages/${id}/similar`),
  clusters: (level: 'works' | 'passages', k?: number) => req<S.Clusters>('GET', `/semantic/clusters?level=${level}${k ? `&k=${k}` : ''}`),
  voices: () => req<S.Voices>('GET', '/semantic/voices'),
  concepts: (thinkerId?: number) => req<S.Concepts>('GET', `/semantic/concepts?${thinkerId ? `thinker_id=${thinkerId}&` : ''}top=20`),
  ideas: (tid: number) => req<S.Ideas>('GET', `/semantic/thinkers/${tid}/ideas`),
  judge: (tid: number) => req<{ judged: number; considered: number; ai: unknown; tensions: S.Tension[] }>('POST', `/semantic/thinkers/${tid}/tensions/judge`, {}),
  refine: (tid: number) => req<{ labelled: number; considered: number }>('POST', `/semantic/thinkers/${tid}/relations/refine`, {}),
};

export const PALETTE = ['#6ea8fe', '#5fbf7f', '#e0b04a', '#c792ea', '#e06c6c', '#4fd1c5', '#f78c6c', '#a3be8c', '#d6a5ff', '#9fb4c9', '#e5c07b', '#7bd3ea'];
export const colorOf = (i: number) => PALETTE[i % PALETTE.length];
export const notInDemo = (e: unknown) => e instanceof Error && /^(404|403):/.test(e.message);
