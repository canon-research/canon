import type { Schema } from '../engagement/types';

export interface PerThinker { thinker_id: number; events: number; texts: number; first_year?: number | null; last_year?: number | null; depth: string; depth_label: string; weight: number }
export interface SharedRow { person_id: number; name: string; per_thinker: PerThinker[]; min: number; sum: number; held: boolean; known: boolean; log_ratio?: number }
export interface OnlyRow { person_id: number; name: string; events: number; texts: number; held: boolean; known: boolean; depth: string; depth_label: string; weight: number }
export interface SharedWork { cited_work_id: number; title: string; year: number | null; person_id: number | null; person: string; per_thinker: { thinker_id: number; events: number; texts: number }[]; min: number; sum: number }
export interface Comparison {
  thinkers: { id: number; name: string; persons: number; events: number; texts: number; self_events: number; assessed: number }[];
  ids: number[]; schema: Schema;
  totals: { shared: number; union: number; shared_works: number; union_works: number };
  jaccard: { ids: number[]; persons: number[][]; works: number[][] };
  self_citations: { thinker_id: number; events: number }[];
  mutual: { from: number; to: number; events: number; texts: number }[];
  shared: SharedRow[]; only: { thinker_id: number; total: number; persons: OnlyRow[] }[]; shared_works: SharedWork[];
  intersections: { members: number[]; size: number; examples: string[] }[];
  note: string;
}
export interface Context { event_id: number; work_id: number; work_title: string; year: number | null; page: number; printed_page: string | null; location: string; form: string; snippet: string; note_text: string | null }
export interface Usage {
  person: { id: number; name: string };
  thinkers: { thinker_id: number; name: string; events: number; texts: number; contexts: Context[] }[];
  pairs: { a: number; b: number; score: number | null; label: string; most: { a_event: number; b_event: number; score: number }[]; least: { a_event: number; b_event: number; score: number }[] }[];
  embedding: { model: string; semantic: boolean; note: string };
}
