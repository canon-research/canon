import { IS_STATIC, req } from '../../api';
import type { AIMeta } from '../../types';

export interface EntitySpec { kind: 'person' | 'school' | 'topic'; id: number; label?: string; cone?: boolean }
export interface RunEntity extends EntitySpec { label: string; seed: boolean; persons: number }
export interface Paper {
  ref: string; title: string; authors: string[]; year: number | null; venue: string | null; doi: string | null;
  language: string | null; in_db: boolean; thinker_id?: number;
  w: number[]; c: number[]; breadth: number; balance: number; minw: number; thinkers: number; works: number; cites: number;
  relevance?: number; judgment?: { relevant: boolean; score: number; reason: string; method: string };
}
export interface RunSummary {
  id: number; name: string; entities: string[]; min_entities: number; mode: string; computed_at: string; duration_ms: number;
  paper_count: number; question: string | null;
}
export interface RelevanceState {
  question: string; threshold: number; judged: number; relevant: number; scored: number; at: string; ai: AIMeta;
}
export interface Run extends Omit<RunSummary, "entities"> {
  params: { entities: EntitySpec[]; min_entities: number; mode: string };
  entities: RunEntity[]; histogram: { breadth: number; papers: number }[]; total: number; capped: boolean; cap: number;
  matching: number; papers: Paper[]; relevance: RelevanceState | null;
  parked?: { collection_id: number; collection: string; count: number; proposal_id: number | null; status: string } | null;
  ai?: AIMeta;
}
export interface Evidence {
  ref: string; title: string; authors: string[]; year: number | null; in_db: boolean | null; doi: string | null; venue: string | null;
  cards: { entity: string; label: string; works: { person: string; title: string; year: number | null; cites: number }[] }[];
}
export interface Options {
  thinkers: { id: number; thinker_id: number; name: string; held: number; known: number }[];
  persons: { id: number; name: string; citations: number }[];
  collections: Collection[]; schools_available: boolean; can_harvest: boolean;
  tiers: { held_texts: number; known_works: number; known_papers: number; watches: number };
}
export interface Collection { id: number; name: string; description: string; papers: number }
export interface CollectionDetail extends Collection {
  items: { ref: string; title: string; authors: string[]; year: number | null; note: string; in_db: boolean; doi: string | null }[];
}
export interface Job {
  id: number; person_id: number; person: string; status: string; step: string; progress: number; total: number;
  works_found: number; papers_added: number; citations_added: number; error: string | null; created_at: string; finished_at: string | null;
}
export interface Watch {
  id: number; person_id: number | null; school_id: number | null; name: string; kind: string; schedule: string;
  new_count: number; last_checked: string | null; last_error: string | null; due: boolean;
}
export interface Coverage {
  coverage: {
    person_id: number; name: string; known_works: number; works_harvested: number; held_texts: number; known_held: number;
    citations_harvested: number; citations_expected: number; openalex_id: string | null; last_harvested: string | null;
  };
  works: { id: number; title: string; year: number | null; cited_by_count: number; held: boolean; citing_papers: number; harvested: boolean }[];
  jobs: Job[]; watch: Watch | null; can_harvest: boolean;
}
export interface SchoolRow { id: number; name: string }

export interface RelevanceBody {
  question: string; scope?: number; judge?: boolean; judge_top?: number; use_ai?: boolean; budget_usd?: number;
  threshold?: number; park_collection_id?: number | null; park_name?: string | null;
}

const q = (o: Record<string, string | number>) => '?' + new URLSearchParams(Object.entries(o).map(([k, v]) => [k, String(v)])).toString();

export const triageApi = {
  options: () => req<Options>('GET', '/triage/options'),
  runs: () => req<RunSummary[]>('GET', '/triage/runs'),
  // the static demo serves one fixed file per run, so it is asked without filters (the page filters locally)
  run: (id: number, f?: { show: string; q: string }) =>
    req<Run>('GET', `/triage/runs/${id}${IS_STATIC || !f ? '' : q({ show: f.show, q: f.q, limit: 3000 })}`),
  createRun: (entities: EntitySpec[], min_entities: number, mode: string) =>
    req<Run>('POST', '/triage/runs', { entities, min_entities, mode }),
  recompute: (id: number) => req<Run>('POST', `/triage/runs/${id}/recompute`),
  deleteRun: (id: number) => req<{ deleted: number }>('DELETE', `/triage/runs/${id}`),
  evidence: (id: number, ref: string) => req<Evidence>('GET', `/triage/runs/${id}/papers/${ref}`),
  relevance: (id: number, body: RelevanceBody) => req<Run>('POST', `/triage/runs/${id}/relevance`, body),
  collections: () => req<Collection[]>('GET', '/triage/collections'),
  collection: (id: number) => req<CollectionDetail>('GET', `/triage/collections/${id}`),
  createCollection: (name: string, refs: string[] = []) => req<CollectionDetail>('POST', '/triage/collections', { name, refs }),
  addToCollection: (id: number, refs: string[]) => req<CollectionDetail & { added: number }>('POST', `/triage/collections/${id}/papers`, { refs }),
  removeFromCollection: (id: number, ref: string) => req<CollectionDetail>('DELETE', `/triage/collections/${id}/papers/${ref}`),
  deleteCollection: (id: number) => req<{ deleted: number }>('DELETE', `/triage/collections/${id}`),
  harvestPaper: (ref: string, thinker: string) => req<{ work_id: number | null; events: number }>('POST', `/triage/papers/${ref}/harvest`, { thinker }),
  coverage: (thinkerId: number) => req<Coverage>('GET', `/triage/coverage/thinker/${thinkerId}`),
  harvest: (thinkerId: number, max_works = 25) => req<Job>('POST', `/triage/coverage/thinker/${thinkerId}/harvest`, { max_works }),
  jobs: () => req<Job[]>('GET', '/triage/jobs'),
  cancelJob: (id: number) => req<Job>('POST', `/triage/jobs/${id}/cancel`),
  watches: () => req<Watch[]>('GET', '/triage/watches'),
  watch: (kind: string, id: number, schedule: string) => req<Watch>('POST', '/triage/watches', { kind, id, schedule }),
  setSchedule: (id: number, schedule: string) => req<Watch>('PATCH', `/triage/watches/${id}`, { schedule }),
  unwatch: (id: number) => req<{ deleted: number }>('DELETE', `/triage/watches/${id}`),
  checkWatch: (id: number) => req<{ new: number; note: string; checked_works: number; watch: Watch }>('POST', `/triage/watches/${id}/check`),
  seen: (id: number) => req<Watch>('POST', `/triage/watches/${id}/seen`),
  schools: () => req<SchoolRow[] | { schools: SchoolRow[] }>('GET', '/schools').then((r) => (Array.isArray(r) ? r : r.schools)),
};
