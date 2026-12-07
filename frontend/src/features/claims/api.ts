import { req } from '../../api';
import type { AIMeta } from '../../types';

export interface DiffOp { op: 'equal' | 'replace' | 'quote_only' | 'source_only'; quote: string; source: string }
export interface ClaimCheck {
  id: number; input_text: string; footnote: string; source: 'text' | 'image';
  parsed: { author: string | null; surname: string | null; title: string | null; year: number | null; page: string | null };
  resolution: { work?: string; page?: string; work_score?: number | null };
  work: { id: number; title: string; year: number | null; thinker: string } | null;
  page: number | null; printed_page: string | null; quote: string; quote_status: 'exact' | 'near' | 'missing' | 'none' | 'unchecked';
  similarity: number | null; diff: DiffOp[]; source_excerpt: string;
  verdict: 'accurate' | 'partly' | 'misleading' | 'unsupported' | 'unchecked'; explanation: string; ai: AIMeta; created_at: string | null;
}

export const claimsApi = {
  history: () => req<ClaimCheck[]>('GET', '/claims'),
  get: (id: number) => req<ClaimCheck>('GET', `/claims/${id}`),
  capabilities: () => req<{ images: boolean }>('GET', '/claims/capabilities'),
  check: (body: { text: string; footnote: string; source?: string }) => req<ClaimCheck>('POST', '/claims/check', body),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/claims/${id}`),
  transcribe: (file: File) => { const fd = new FormData(); fd.append('image', file); return req<{ passage: string; footnote: string; ai: AIMeta }>('POST', '/claims/transcribe', undefined, fd); },
};
