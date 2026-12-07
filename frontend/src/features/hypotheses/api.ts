import { req } from '../../api';
import type { AIMeta } from '../../types';

export type Status = 'open' | 'supported' | 'weakened' | 'rejected' | 'parked';
export const STATUSES: Status[] = ['open', 'supported', 'weakened', 'rejected', 'parked'];
export type Stance = 'support' | 'weaken' | 'contradict' | 'irrelevant';
export const STANCES: Stance[] = ['support', 'weaken', 'contradict', 'irrelevant'];
export const STANCE_LABEL: Record<Stance, string> = { support: 'Supports', weaken: 'Weakens', contradict: 'Contradicts', irrelevant: 'Irrelevant' };
export const STANCE_COLOR: Record<Stance, string> = { support: 'green', weaken: 'amber', contradict: 'red', irrelevant: '' };

export type EvidenceCounts = Record<Stance, number> & { total: number };
export interface Hypothesis { id: number; title: string; statement: string; status: Status; confidence: number; tags: string[]; evidence: EvidenceCounts; created_at: string; updated_at: string }
export interface Revision { n: number; statement: string; status: Status; confidence: number; note: string; created_at: string }
export interface EvidenceLink {
  id: number; target_type: 'event' | 'page' | 'memo' | 'passage'; target_id: number | null; work_id: number | null; page: number | null; printed_page: string | null;
  quote: string; stance: Stance; note: string; added_by: 'human' | 'ai'; created_at: string; label: string; excerpt: string; work_title: string | null;
  year: number | null; open: { workId: number; page: number } | null; cited_work_id: number | null;
}
export interface TestBrief { id: number; hypothesis_id: number | null; claim: string; counts: Record<Stance, number>; created_at: string; passages: number }
export interface Passage {
  work_id: number; title: string; year: number | null; thinker_id: number; thinker: string; page: number; printed_page: string | null;
  excerpt: string; score: number; via: string[]; stance: Stance; reason: string; method: 'llm' | 'rules';
}
export interface ClaimTest extends TestBrief { thinker_ids: number[]; results: Passage[]; summary: string; ai: { classify?: AIMeta; summary?: AIMeta } }
export interface HypothesisDetail extends Hypothesis { revisions: Revision[]; links: EvidenceLink[]; tests: TestBrief[] }

export interface EvidenceIn { target_type: string; target_id?: number; work_id?: number; page?: number; quote?: string; stance: Stance; note?: string; added_by?: 'human' | 'ai' }

export const hypApi = {
  list: () => req<Hypothesis[]>('GET', '/hypotheses'),
  get: (id: number) => req<HypothesisDetail>('GET', `/hypotheses/${id}`),
  create: (body: { title: string; statement: string; status?: Status; confidence?: number; tags?: string[] }) => req<HypothesisDetail>('POST', '/hypotheses', body),
  patch: (id: number, body: Partial<{ title: string; statement: string; status: Status; confidence: number; tags: string[]; note: string }>) => req<HypothesisDetail>('PATCH', `/hypotheses/${id}`, body),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/hypotheses/${id}`),
  addEvidence: (id: number, body: EvidenceIn) => req<EvidenceLink>('POST', `/hypotheses/${id}/evidence`, body),
  patchEvidence: (id: number, body: { stance?: Stance; note?: string }) => req<EvidenceLink>('PATCH', `/evidence/${id}`, body),
  removeEvidence: (id: number) => req<{ deleted: number }>('DELETE', `/evidence/${id}`),
  test: (id: number, body: { thinker_ids?: number[]; limit?: number }) => req<ClaimTest>('POST', `/hypotheses/${id}/test`, body),
  testClaim: (claim: string, thinker_ids?: number[]) => req<ClaimTest>('POST', '/claims/test', { claim, thinker_ids: thinker_ids || [] }),
  getTest: (id: number) => req<ClaimTest>('GET', `/claim-tests/${id}`),
  propose: (testId: number, hypothesis_id: number, indices: number[] = []) => req<{ proposals: number[] }>('POST', `/claim-tests/${testId}/propose`, { hypothesis_id, indices }),
};
