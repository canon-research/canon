import type { AIMeta } from '../../types';

export interface DepthDef { key: string; label: string; weight: number }
export interface RelationDef { key: string; label: string; cues?: string[] }
export interface Schema { id: number; name: string; is_default: boolean; is_active: boolean; depths: DepthDef[]; relations: RelationDef[] }
export interface SchemaList { active: number; schemas: Schema[] }

export interface Relation { label: string; name: string; event_ids: number[] }
export interface Judgment {
  id: number; person_id: number; cited_work_id: number | null; depth: string; depth_label: string; relations: Relation[];
  rationale: string; summary: string; evidence: number[]; coverage: { located: number; total: number };
  method: 'rules' | 'llm' | 'human'; model: string; cost_usd: number; status: 'auto' | 'human'; updated_at: string | null;
}
export interface Passage {
  event_id: number; work_id: number; work_title: string; year: number | null; page: number; printed_page: string | null;
  location: string; form: string; snippet: string; note_text: string | null;
}
export interface Overview {
  thinker: { id: number; name: string }; schema: Schema;
  works: { total: number; assessed: number }; persons: { total: number; assessed: number };
  distribution: { key: string; label: string; works: number }[];
  top_central: { cited_work_id: number; title: string; year: number | null; person_id: number; person: string; events: number; texts: number; summary: string; status: string }[];
  top_depth: string; methods: Record<string, number>; human: number; relation_totals: Record<string, number>;
  last_run: string | null; caveat: string;
}
export interface TableRow {
  person_id: number; name: string; events: number; texts: number; depth: string; depth_label: string; importance: number;
  relations: { name: string; count: number }[]; summary: string; rationale: string; status: string | null; method: string | null;
  model: string; judgment: Judgment | null; works_judged: number; works_total: number; held: boolean;
}
export interface JudgmentTable { schema: Schema; total: number; rows: TableRow[] }
export interface PersonInfo {
  depth: string; depth_label: string; weight: number; rationale: string; summary: string; relations: Record<string, number>;
  relation_keys: Record<string, number>; status: string; method: string; model: string; importance: number;
}
export interface PeopleMap { schema: Schema; assessed: number; people: Record<string, PersonInfo> }
export interface WorkBlock {
  cited_work_id: number; title: string; year: number | null; events: number; texts: number; depth: string; depth_label: string;
  weight: number; importance: number; judgment: Judgment | null; passages: Passage[];
}
export interface PersonDetail {
  thinker: { id: number; name: string }; person: { id: number; name: string }; schema: Schema; events: number;
  depth: string; depth_label: string; person_judgment: { judgment: Judgment | null; passages: Passage[] };
  works: WorkBlock[]; unattributed_events: number;
}
export interface CitedBack {
  held: boolean; cited_back: boolean | null; events: number; texts: number; text: string;
  other?: { id: number; name: string };
  examples: { event_id: number; work_id: number; work_title: string; year: number | null; page: number; printed_page: string | null; snippet: string }[];
}
export interface RunResult {
  dry_run: boolean; persons?: number; rule_based?: number; llm_persons?: number; estimate_usd?: number; cap_usd?: number;
  ai_available?: boolean; human_kept: number; note?: string;
  judged?: number; by_llm?: number; by_rules?: number; cost_usd?: number; capped?: boolean; ai?: AIMeta;
}
export interface HistoryEntry { id: number; at: string; actor: string; action: string; before: Record<string, unknown>; after: Record<string, unknown> }
export interface Explain { event_id: number; paragraph: string; ai: AIMeta }
export interface Timeline {
  thinker: { id: number; name: string }; year_from: number | null; year_to: number | null; undated: number;
  years: { year: number; events: number; texts: number }[]; max_count: number;
  totals: { events: number; persons: number };
  persons: { id: number; name: string; total: number; texts: number; first_year: number | null; last_year: number | null; peak_year: number | null; peak_count: number; by_year: [number, number][] }[];
}
