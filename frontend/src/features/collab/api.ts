import { req } from '../../api';

export type Role = 'viewer' | 'editor' | 'owner';
export interface Status { mode: 'single' | 'multi'; auth_enabled: boolean; forced_by_env: boolean; users: number; demo: boolean; can_bootstrap: boolean; roles: Role[] }
export interface CollabUser { id: number; name: string; email: string; is_admin: boolean; created_at: string | null; last_seen: string | null }
export interface Me { auth_enabled: boolean; signed_in: boolean; user: CollabUser | null; role: Role | null; project_id: number }
export interface Member extends CollabUser { user_id: number; role: Role; added_at: string | null }
export interface Invite { id: number; role: Role; note: string; state: 'open' | 'used' | 'expired' | 'revoked'; created_at: string | null; expires_at: string | null; used_by: string | null; token?: string; link?: string }
export interface Suggestion { field: string; original: string; proposed: string }
export interface CommentT {
  id: number; entity: string; entity_id: string; parent_id: number | null; author_id: number | null; author: string; body: string;
  resolved: boolean; suggestion: Suggestion | null; suggestion_status: 'pending' | 'accepted' | 'rejected' | null; created_at: string | null; edited_at: string | null;
}
export type ShareKind = 'universe' | 'compare' | 'triage' | 'school' | 'memo' | 'hypothesis' | 'view';
export type Scope = 'private' | 'link' | 'public';
export interface Share { id: number; kind: ShareKind; title: string; route: string; scope: Scope; state: 'active' | 'revoked' | 'expired'; created_by: string; created_at: string | null; expires_at: string | null; views: number; token?: string; path?: string }
export interface SharedView { title: string; kind: ShareKind; scope: Scope; snapshot: unknown; created_at: string | null; created_by: string; route: string }
export interface Remote { id: number; name: string; base_url: string; token_set: boolean; corpus: boolean; last_pushed_at: string | null; last_pulled_at: string | null; status: 'never' | 'ok' | 'error'; last_error: string }
export interface Activity { id: number; user: string; action: string; entity: string; entity_id: string; summary: string; at: string | null }

export const TOKEN_KEY = 'canon.token';
export const getToken = () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } };
export const setToken = (t: string | null) => { try { if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ } };

export const collabApi = {
  status: () => req<Status>('GET', '/collab/status'),
  me: () => req<Me>('GET', '/collab/me'),
  bootstrap: (name: string, email: string) => req<{ token: string; user: CollabUser }>('POST', '/collab/bootstrap', { name, email }),
  disable: () => req<Status>('POST', '/collab/disable'),
  rotateToken: () => req<{ token: string }>('POST', '/collab/me/token'),
  members: () => req<Member[]>('GET', '/collab/members'),
  setRole: (uid: number, role: Role) => req<Member>('PUT', `/collab/members/${uid}`, { role }),
  removeMember: (uid: number) => req<{ removed: number }>('DELETE', `/collab/members/${uid}`),
  invites: () => req<Invite[]>('GET', '/collab/invites'),
  invite: (role: Role, note = '', days = 7) => req<Invite>('POST', '/collab/invites', { role, note, days }),
  revokeInvite: (id: number) => req<Invite>('DELETE', `/collab/invites/${id}`),
  join: (token: string, name: string, email: string) => req<{ token: string | null; user: CollabUser; role: Role; project: { id: number; name: string } }>('POST', '/collab/join', { token, name, email }),
  activity: () => req<Activity[]>('GET', '/collab/activity'),
  comments: (entity: string, id: string | number) => req<CommentT[]>('GET', `/collab/comments?entity=${encodeURIComponent(entity)}&entity_id=${encodeURIComponent(String(id))}`),
  comment: (body: { entity: string; entity_id: string | number; body: string; parent_id?: number; suggestion?: Suggestion }) => req<CommentT>('POST', '/collab/comments', body),
  patchComment: (id: number, body: { body?: string; resolved?: boolean }) => req<CommentT>('PATCH', `/collab/comments/${id}`, body),
  deleteComment: (id: number) => req<{ deleted: number }>('DELETE', `/collab/comments/${id}`),
  accept: (id: number, force = false) => req<CommentT>('POST', `/collab/comments/${id}/accept`, { force }),
  reject: (id: number) => req<CommentT>('POST', `/collab/comments/${id}/reject`),
  shares: () => req<Share[]>('GET', '/collab/shares'),
  share: (body: { kind: ShareKind; title: string; snapshot: unknown; scope: Scope; route?: string; days?: number }) => req<Share>('POST', '/collab/shares', body),
  patchShare: (id: number, body: { scope?: Scope; revoked?: boolean; title?: string }) => req<Share>('PATCH', `/collab/shares/${id}`, body),
  deleteShare: (id: number) => req<{ deleted: number }>('DELETE', `/collab/shares/${id}`),
  shared: (token: string) => req<SharedView>('GET', `/share/${encodeURIComponent(token)}`),
  gallery: () => req<Share[]>('GET', '/share/gallery'),
  htmlUrl: (token: string) => `/api/share/${encodeURIComponent(token)}/html`,
  remotes: () => req<Remote[]>('GET', '/collab/sync'),
  addRemote: (body: { name: string; base_url: string; token: string; corpus: boolean }) => req<Remote>('POST', '/collab/sync', body),
  deleteRemote: (id: number) => req<{ deleted: number }>('DELETE', `/collab/sync/${id}`),
  push: (id: number) => req<Remote>('POST', `/collab/sync/${id}/push`),
  pull: (id: number) => req<Remote>('POST', `/collab/sync/${id}/pull`, { confirm: true }),
  folderExport: (path: string) => req<{ file: string; bytes: number }>('POST', '/collab/folder/export', { path }),
  folderImport: (path: string) => req<{ results: { file: string; created?: boolean; project_id?: number; error?: string }[] }>('POST', '/collab/folder/import', { path }),
};

/** A downloadable HTML page for a snapshot, without sharing it. */
export async function downloadHtml(title: string, kind: ShareKind, snapshot: unknown) {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const t = getToken(); if (t) headers.Authorization = `Bearer ${t}`;
  let pid: string | null = null; try { pid = localStorage.getItem('canon.project'); } catch { /* ignore */ }
  if (pid) headers['X-Canon-Project'] = pid;
  const r = await fetch('/api/collab/html', { method: 'POST', headers, body: JSON.stringify({ title, kind, snapshot }) });
  if (!r.ok) throw new Error(`${r.status}: ${r.statusText}`);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(await r.blob());
  a.download = `${title.replace(/[^\w-]+/g, '-').toLowerCase() || 'canon'}.html`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
