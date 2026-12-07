import { req } from '../../api';
import type { AIMeta } from '../../types';
import type { Proposal } from '../projectsApi';

export type Circle = 'founder' | 'member' | 'associate';
export const CIRCLES: Circle[] = ['founder', 'member', 'associate'];

export interface SchoolRow {
  id: number; name: string; description: string; color: string; created_by: 'human' | 'ai';
  parent_ids: number[]; child_ids: number[]; member_count: number; cone_count: number;
}
export interface SchoolIndex { schools: SchoolRow[]; counts: { schools: number; trees: number; standalone: number; edges: number } }
export interface SchoolDetail extends SchoolRow {
  source: string; created_at: string; parents: { id: number; name: string }[]; children: { id: number; name: string }[];
}
export interface Status { autopilot: boolean; pending: number; auto_applied: number }

export interface Member {
  person_id: number; name: string; circle: Circle; added_by: 'human' | 'ai'; source: string; note: string; added_at: string;
  held: boolean; thinker_id: number | null; events: number; texts_citing: number; direct: boolean; from_school: string | null;
}
export interface Candidate {
  person_id: number; name: string; score: number; texts_co: number; pages_co: number; texts_citing: number; detail: string;
  why: { work_id: number; title: string; year: number | null; thinker: string; members: string[] }[];
}
export interface PersonHit { person_id: number; name: string; events: number; member: boolean }

export interface CitingPaper {
  work_id: number; title: string; year: number | null; thinker_id: number; thinker: string; events: number;
  members_cited: number; works_cited: number; members: { person_id: number; name: string; events: number }[];
}
export interface Citations {
  school: { id: number; name: string }; cone: boolean; total_events: number;
  members: { person_id: number; name: string; circle: Circle; events: number; texts_citing: number }[];
  papers: CitingPaper[];
  authors: { thinker_id: number; name: string; events: number; texts_citing: number; members_cited: number; share: number }[];
  by_year: { year: number; events: number }[];
  member_years: { person_id: number; name: string; series: { year: number; events: number }[] }[];
}
export interface Cross {
  school: { id: number; name: string }; thinkers: string[];
  cited?: { person_id: number; name: string; events: number; by: Record<string, number> }[];
  other?: { id: number; name: string }; other_thinkers?: string[];
  shared?: { person_id: number; name: string; events: number; other_events: number; by: Record<string, number>; other_by: Record<string, number> }[];
}
export interface SavedList { id: number; name: string; kind: 'papers' | 'authors'; created_at: string; items: { id: number; label: string; work_id?: number; thinker_id?: number }[] }

export interface Growth {
  school: { id: number; name: string }; cone: boolean;
  events: { kind: string; at: string; person_id: number | null; person: string | null; label: string; by: string }[];
  members_over_time: { at: string; members: number }[];
  current_members: { person_id: number; name: string; circle: Circle; added_at: string }[];
  citations_by_year: { year: number; events: number }[];
  member_years: Citations['member_years'];
}

export interface CompareCard { school_id: number; name: string; events: number; members_cited: number;
  people: { person_id: number; name: string; events: number; works: { id: number | null; title: string; year: number | null; events: number }[] }[] }
export interface Compare {
  schools: { id: number; name: string; color: string; members: number }[]; cone: boolean; note: string;
  rows: { work_id: number; title: string; year: number | null; thinker_id: number; thinker: string; balance: number; events: number; schools: CompareCard[] }[];
  shared_members: { person_id: number; name: string }[];
}
export interface ThinkerCompare {
  thinker: { id: number; name: string }; cone: boolean; total_events: number; texts: number; note: string;
  rows: { school_id: number; name: string; color: string; members: number; events: number; members_cited: number; texts_citing: number; share: number; top: { person_id: number; name: string; events: number }[] }[];
}
export interface SuggestResult { ai: AIMeta; proposals: Proposal[]; queued: number; applied: number; skipped: number; message: string }
export type SuggestAction = 'members' | 'grow' | 'derive' | 'discover' | 'extend';

const q = (cone: boolean) => `?cone=${cone}`;
export const schoolsApi = {
  index: () => req<SchoolIndex>('GET', '/schools'),
  status: () => req<Status>('GET', '/schools/status'),
  detail: (id: number) => req<SchoolDetail>('GET', `/schools/${id}`),
  create: (body: { name: string; description?: string; parent_id?: number | null }) => req<SchoolDetail>('POST', '/schools', body),
  patch: (id: number, body: { name?: string; description?: string; color?: string }) => req<SchoolDetail>('PATCH', `/schools/${id}`, body),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/schools/${id}`),
  addParent: (id: number, school_id: number) => req<SchoolDetail>('POST', `/schools/${id}/parents`, { school_id }),
  addChild: (id: number, school_id: number) => req<SchoolDetail>('POST', `/schools/${id}/children`, { school_id }),
  removeParent: (id: number, other: number) => req<SchoolDetail>('DELETE', `/schools/${id}/parents/${other}`),
  removeChild: (id: number, other: number) => req<SchoolDetail>('DELETE', `/schools/${id}/children/${other}`),
  members: (id: number, cone: boolean) => req<{ members: Member[]; note: string }>('GET', `/schools/${id}/members${q(cone)}`),
  addMember: (id: number, body: { person_id?: number; person_name?: string; circle: Circle; note?: string }) => req<{ person_id: number; name: string }>('POST', `/schools/${id}/members`, body),
  patchMember: (id: number, pid: number, body: { circle?: Circle; note?: string }) => req<unknown>('PATCH', `/schools/${id}/members/${pid}`, body),
  removeMember: (id: number, pid: number) => req<unknown>('DELETE', `/schools/${id}/members/${pid}`),
  people: (text: string, school_id: number) => req<PersonHit[]>('GET', `/schools/people?q=${encodeURIComponent(text)}&school_id=${school_id}`),
  candidates: (id: number) => req<{ candidates: Candidate[] }>('GET', `/schools/${id}/suggest-members`),
  citations: (id: number, cone: boolean) => req<Citations>('GET', `/schools/${id}/citations${q(cone)}`),
  cross: (id: number, other?: number) => req<Cross>('GET', `/schools/${id}/cross${other ? `?other=${other}` : ''}`),
  growth: (id: number, cone: boolean) => req<Growth>('GET', `/schools/${id}/growth${q(cone)}`),
  lists: (id: number) => req<SavedList[]>('GET', `/schools/${id}/lists`),
  saveList: (id: number, body: { name: string; kind: 'papers' | 'authors'; items: number[] }) => req<SavedList>('POST', `/schools/${id}/lists`, body),
  deleteList: (id: number, lid: number) => req<unknown>('DELETE', `/schools/${id}/lists/${lid}`),
  compare: (ids: number[], cone: boolean) => req<Compare>('GET', `/schools/compare?ids=${[...ids].sort((a, b) => a - b).join(',')}&cone=${cone}`),
  thinker: (tid: number) => req<ThinkerCompare>('GET', `/schools/thinker/${tid}?cone=true`),
  suggest: (body: { action: SuggestAction; school_id?: number; phrase?: string; person_id?: number; person_ids?: number[]; thinker_ids?: number[]; use_ai: boolean }) =>
    req<SuggestResult>('POST', '/schools/suggest', body),
};
