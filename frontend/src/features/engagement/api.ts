import { filterQuery, req } from '../../api';
import type { Filters } from '../../types';
import type * as T from './types';

const B = '/engagement';

export const engagementApi = {
  schemas: () => req<T.SchemaList>('GET', `${B}/schemas`),
  createSchema: (body: { name: string; depths: Partial<T.DepthDef>[]; relations: Partial<T.RelationDef>[] }) => req<T.Schema>('POST', `${B}/schemas`, body),
  updateSchema: (id: number, body: { name: string; depths: Partial<T.DepthDef>[]; relations: Partial<T.RelationDef>[] }) => req<T.Schema>('PUT', `${B}/schemas/${id}`, body),
  activate: (id: number) => req<T.Schema>('POST', `${B}/schemas/${id}/activate`),
  deleteSchema: (id: number) => req<{ deleted: number }>('DELETE', `${B}/schemas/${id}`),
  overview: (tid: number) => req<T.Overview>('GET', `${B}/thinkers/${tid}/overview`),
  table: (tid: number) => req<T.JudgmentTable>('GET', `${B}/thinkers/${tid}/judgments`),
  people: (tid: number) => req<T.PeopleMap>('GET', `${B}/thinkers/${tid}/people`),
  person: (tid: number, pid: number) => req<T.PersonDetail>('GET', `${B}/thinkers/${tid}/persons/${pid}`),
  citedBack: (tid: number, pid: number) => req<T.CitedBack>('GET', `${B}/thinkers/${tid}/persons/${pid}/cited-back`),
  timeline: (tid: number, f: Filters) => req<T.Timeline>('GET', `${B}/thinkers/${tid}/timeline?${filterQuery(f)}`),
  run: (tid: number, body: { use_llm: boolean; cap_usd: number; dry_run: boolean; top: number; only_missing?: boolean }) =>
    req<T.RunResult>('POST', `${B}/thinkers/${tid}/run`, body),
  override: (tid: number, body: { person_id: number; cited_work_id?: number | null; depth?: string; relations?: { label: string; event_ids?: number[] }[]; rationale?: string }) =>
    req<T.Judgment>('PUT', `${B}/thinkers/${tid}/judgment`, body),
  revert: (jid: number) => req<T.Judgment | { deleted: number }>('DELETE', `${B}/judgments/${jid}`),
  history: (jid: number) => req<T.HistoryEntry[]>('GET', `${B}/judgments/${jid}/history`),
  explain: (eid: number, ai = false) => req<T.Explain>('GET', `${B}/events/${eid}/explain${ai ? '?use_ai=true' : ''}`),
};
