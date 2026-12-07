import { req, storedProjectId } from '../../api';
import type { AIMeta } from '../../types';

export interface Item {
  id: number; kind: 'held_work' | 'cited_work' | 'external'; ref_id: number | null; title: string; year: number | null; authors: string;
  role: string; must: boolean; acquisition: 'wanted' | 'arrived' | 'being_fetched' | 'not_found'; read: boolean; manual: boolean;
  section_index: number; order: number; note: string;
}
export interface Counts { items: number; wanted: number; wanted_must: number; arrived: number; being_fetched: number; not_found: number; read: number; must: number }
export interface BundleSummary {
  id: number; name: string; description: string; origin: string; origin_ref: number | null; origin_query: string; status: 'current' | 'stale';
  assembled_at: string | null; counts: Counts; counts_line: string; readings_line: string; export_path: string;
}
export interface Bundle extends BundleSummary {
  outline: { index: number; title: string }[]; items: Item[]; sections: { index: number; title: string; items: Item[] }[]; unplaced: Item[];
  footnote?: { event_id: number; work_id: number; page: number; marker: string | null; note_text: string | null } | null; ai?: AIMeta;
}
export interface FootnoteOpt { event_id: number; page: number; marker: string | null; note_text: string; cites: number }
export interface WorkHit { id: number; title: string; year: number | null; thinker: string }

export const bundlesApi = {
  list: () => req<BundleSummary[]>('GET', '/bundles'),
  get: (id: number) => req<Bundle>('GET', `/bundles/${id}`),
  create: (name: string, description = '') => req<Bundle>('POST', '/bundles', { name, description }),
  fromFootnote: (event_id: number, name = '') => req<Bundle>('POST', '/bundles/from-footnote', { event_id, name }),
  fromSearch: (q: string) => req<Bundle>('POST', '/bundles/from-search', { q }),
  footnotes: (work_id: number) => req<FootnoteOpt[]>('GET', `/bundles/footnotes?work_id=${work_id}`),
  workSearch: (q: string) => req<WorkHit[]>('GET', `/bundles/work-search?q=${encodeURIComponent(q)}`),
  patch: (id: number, body: { name?: string; description?: string }) => req<Bundle>('PATCH', `/bundles/${id}`, body),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/bundles/${id}`),
  addItem: (id: number, body: { kind: string; work_id?: number; title?: string; must?: boolean }) => req<Bundle>('POST', `/bundles/${id}/items`, body),
  patchItem: (id: number, iid: number, body: Partial<Pick<Item, 'must' | 'read' | 'acquisition' | 'note'>>) => req<Bundle>('PATCH', `/bundles/${id}/items/${iid}`, body),
  removeItem: (id: number, iid: number) => req<Bundle>('DELETE', `/bundles/${id}/items/${iid}`),
  assemble: (id: number) => req<Bundle>('POST', `/bundles/${id}/assemble`),
  rebuild: (id: number) => req<Bundle>('POST', `/bundles/${id}/rebuild`),
  exportUrl: (id: number, format: 'markdown' | 'bibtex' | 'zip') => {
    const pid = storedProjectId();
    return `/api/bundles/${id}/export?format=${format}${pid ? `&project=${pid}` : ''}`;
  },
};
