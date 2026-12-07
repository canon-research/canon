import { req } from '../api';

export interface Project {
  id: number; name: string; description: string; color: string; starred: boolean; archived: boolean;
  is_default: boolean; autopilot: boolean; settings: Record<string, unknown>; thinkers: number; works: number;
  created_at: string | null; updated_at: string | null;
}
export interface SavedView { id: number; name: string; kind: string; route: string; state: Record<string, unknown>; starred: boolean; created_at: string | null }
export interface Proposal {
  id: number; kind: string; label: string; summary: string; detail: string; payload: Record<string, unknown>;
  source: string; group: string; status: string; error: string | null; undoable: boolean; created_at: string | null; decided_at: string | null;
}
export interface ImportReport { works_added: number; events: number; thinkers: number; missing_thinkers: string[]; warnings: string[] }

export const projectsApi = {
  list: (archived = false) => req<Project[]>('GET', `/projects${archived ? '?archived=true' : ''}`),
  current: () => req<Project>('GET', '/projects/current'),
  create: (body: { name: string; description?: string; thinker_ids?: number[] }) => req<Project>('POST', '/projects', body),
  patch: (id: number, body: Partial<Project>) => req<Project>('PATCH', `/projects/${id}`, body),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/projects/${id}`),
  duplicate: (id: number) => req<{ project: Project; report: ImportReport }>('POST', `/projects/${id}/duplicate`),
  exportUrl: (id: number) => `/api/projects/${id}/export`,
  exportData: (id: number, corpus = true) => req<Record<string, unknown>>('GET', `/projects/${id}/export?corpus=${corpus}`),
  importData: (data: unknown, name?: string) => req<{ project: Project; report: ImportReport }>('POST', '/projects/import', { data, name }),
  addThinker: (pid: number, tid: number) => req<Project>('POST', `/projects/${pid}/thinkers/${tid}`),
  removeThinker: (pid: number, tid: number) => req<Project>('DELETE', `/projects/${pid}/thinkers/${tid}`),
  available: (pid: number) => req<{ id: number; name: string }[]>('GET', `/projects/${pid}/available-thinkers`),
  views: () => req<SavedView[]>('GET', '/views'),
  saveView: (body: { name: string; route: string; kind?: string; state?: Record<string, unknown> }) => req<SavedView>('POST', '/views', body),
  patchView: (id: number, body: Partial<SavedView>) => req<SavedView>('PATCH', `/views/${id}`, body),
  deleteView: (id: number) => req<{ deleted: number }>('DELETE', `/views/${id}`),
  stars: (entity?: string) => req<{ entity: string; entity_id: number }[]>('GET', `/stars${entity ? `?entity=${entity}` : ''}`),
  star: (entity: string, id: number, on: boolean) => req<{ starred: boolean }>(on ? 'PUT' : 'DELETE', `/stars/${entity}/${id}`),
  queue: (status?: string) => req<{ autopilot: boolean; counts: Record<string, number>; items: Proposal[] }>('GET', `/queue${status ? `?status=${status}` : ''}`),
  decide: (id: number, action: 'approve' | 'reject' | 'undo') => req<Proposal>('POST', `/queue/${id}/${action}`),
  bulk: (action: 'approve' | 'reject', group?: string, ids?: number[]) => req<{ done: number }>('POST', '/queue/bulk', { action, group, ids: ids || [] }),
};
