import { req } from '../../api';
import type { AIMeta } from '../../types';

export type MemoKind = 'memo' | 'analysis' | 'essay' | 'outline';
export const KINDS: MemoKind[] = ['memo', 'analysis', 'essay', 'outline'];
export const KIND_LABEL: Record<MemoKind, string> = { memo: 'Memo', analysis: 'Analysis', essay: 'Essay', outline: 'Outline' };
export type Style = 'chicago' | 'apa' | 'mla';

export interface Attachment { entity: string; id: string; label: string; route: string | null }
export interface MemoBrief {
  id: number; title: string; kind: MemoKind; generator: string; pinned: boolean; ai_generated: boolean; ai_model: string | null;
  cost_usd: number; attachments: Attachment[]; excerpt: string; words: number; versions: number; created_at: string; updated_at: string;
}
export interface RefInfo { label: string; entry: string }
export interface Memo extends MemoBrief { body: string; refs: Record<string, RefInfo>; ai?: AIMeta | null }
export interface VersionBrief {
  n: number; title: string; source: string; method: string; ai_generated: boolean; ai_model: string | null; cost_usd: number;
  note: string; added: number; removed: number; words: number; created_at: string;
}
export interface VersionFull extends Omit<VersionBrief, 'added' | 'removed' | 'words'> { body: string; diff: string[] }
export interface ExportOptions { styles: { key: Style; label: string }[]; formats: string[]; zotero: boolean }
export interface ExportResult { format: string; style: string; filename: string; mime: string; content: string; bib: string | null; bib_filename?: string; references: number }
export interface AskSource { n: number; title: string; year: number | null; thinker: string; work_id: number; page: number; printed_page: string | null; excerpt: string; token: string; score: number }
export interface AskResult { answer: string; sources: AskSource[]; ai: AIMeta; memo_id?: number }
export interface ZoteroReport { collection_name: string; candidates: number; exported: number; skipped_known: number; failed: { title: string; message: string }[] }

export const memosApi = {
  list: () => req<MemoBrief[]>('GET', '/memos'),
  get: (id: number) => req<Memo>('GET', `/memos/${id}`),
  create: (body: { title: string; body?: string; kind?: MemoKind; attachments?: { entity: string; id: number | string }[] }) => req<Memo>('POST', '/memos', body),
  patch: (id: number, body: Partial<{ title: string; body: string; kind: MemoKind; pinned: boolean; note: string; attachments: { entity: string; id: number | string }[] }>) => req<Memo>('PATCH', `/memos/${id}`, body),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/memos/${id}`),
  versions: (id: number) => req<VersionBrief[]>('GET', `/memos/${id}/versions`),
  version: (id: number, n: number) => req<VersionFull>('GET', `/memos/${id}/versions/${n}`),
  restore: (id: number, n: number) => req<Memo>('POST', `/memos/${id}/versions/${n}/restore`),
  options: () => req<ExportOptions>('GET', '/memos/export-options'),
  exportMemo: (id: number, format: string, style: Style) => req<ExportResult>('GET', `/memos/${id}/export?format=${format}&style=${style}`),
  exportHypothesis: (id: number, format: string, style: Style) => req<ExportResult>('GET', `/hypotheses/${id}/export?format=${format}&style=${style}`),
  zoteroMemo: (id: number, collection: string) => req<ZoteroReport>('POST', `/memos/${id}/zotero`, { collection }),
  zoteroHypothesis: (id: number, collection: string) => req<ZoteroReport>('POST', `/hypotheses/${id}/zotero`, { collection }),
  authorAnalysis: (thinker_id: number) => req<Memo>('POST', '/memos/generate/author-analysis', { thinker_id }),
  pairMemo: (a: number, b: number) => req<Memo>('POST', '/memos/generate/pair', { a, b }),
  outline: (body: { title?: string; hypothesis_id?: number; event_ids?: number[]; passages?: { work_id: number; page: number; excerpt?: string }[] }) =>
    req<Memo>('POST', '/memos/generate/outline', body),
  ask: (thinker_id: number, question: string, save = false) => req<AskResult>('POST', '/memos/ask', { thinker_id, question, save }),
};

export function download(name: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime + ';charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

export const shortDate = (iso: string) => iso.slice(0, 10);
