import { req } from '../../api';
import type { AIMeta } from '../../types';

export interface StepInfo extends AIMeta { at?: string }
export interface Member {
  id: number; person_id: number | null; name: string; circle: 'founder' | 'member' | 'associate'; origin: 'ai' | 'rule' | 'human' | 'school';
  why: string; match_note: string; engaged: boolean; checked: boolean; events: number; texts: number; year_first: number | null;
  year_last: number | null; works_held: number; works_cited: number; lenses: string[]; dossier: string; dossier_model: string;
  dossier_cost: number; pair_status: string; decision: 'keep' | 'strike';
}
export interface CohortSummary {
  id: number; phrase: string; thinker_id: number; thinker: string | null; status: string; cap_usd: number; spent_usd: number;
  estimate_usd: number; status_line: string; thesis: string; members: number; engaged: number; never_cited: number; created_at: string | null;
}
export interface Cohort extends CohortSummary {
  plan: string; plan_model: string; memo: string; estimates: Record<string, number>; estimate_text: string;
  steps: Record<string, StepInfo>; member_list: Member[];
}
export interface StepResult { step: string; cohort: Cohort; ran?: string[]; blocked?: string | null; made?: number; added?: number; ai?: AIMeta }
export type Step = 'plan' | 'members' | 'check' | 'dossiers' | 'memo' | 'all';

export const cohortsApi = {
  list: () => req<CohortSummary[]>('GET', '/cohorts'),
  get: (id: number) => req<Cohort>('GET', `/cohorts/${id}`),
  create: (body: { phrase: string; thinker_id: number; cap_usd: number }) => req<Cohort>('POST', '/cohorts', body),
  patch: (id: number, body: Record<string, unknown>) => req<Cohort>('PATCH', `/cohorts/${id}`, body),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/cohorts/${id}`),
  step: (id: number, step: Step) => req<StepResult>('POST', `/cohorts/${id}/steps/${step}`),
  addMember: (id: number, name: string, circle: string) => req<Member>('POST', `/cohorts/${id}/members`, { name, circle }),
  patchMember: (id: number, mid: number, body: { decision?: string; circle?: string }) => req<Member>('PATCH', `/cohorts/${id}/members/${mid}`, body),
  removeMember: (id: number, mid: number) => req<{ deleted: number }>('DELETE', `/cohorts/${id}/members/${mid}`),
  again: (id: number, mid: number) => req<{ member: Member; cohort: Cohort }>('POST', `/cohorts/${id}/members/${mid}/again`),
};
