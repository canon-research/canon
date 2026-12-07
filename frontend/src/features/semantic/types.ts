import type { AIMeta } from '../../types';

export interface ModelInfo { model: string; semantic: boolean; note: string }
export interface KindCount { total: number; indexed: number }
export interface IndexStatus { model: string; info: ModelInfo; kinds: Record<'chunk' | 'passage' | 'work' | 'thinker', KindCount>; missing: number; ready: boolean }
export interface IndexReport { model: string; chunks: number; passages: number; works: number; thinkers: number; embedded_new: { chunk: number; passage: number }; seconds: number; status: IndexStatus }
export interface Preset { slug: string; q: string; anchor: number | null; anchor_name: string | null; weight: number }
export interface Highlight { start: number; end: number; sentence: string }
export interface Hit {
  passage_id: number; work_id: number; work: string; year: number | null; kind: string; thinker_id: number; thinker: string;
  page: number; printed_page: string | null; text: string; highlight: Highlight; score: number;
}
export interface SearchRes {
  query: string; anchor: { thinker_id: number; name: string; weight: number } | null; model: ModelInfo; indexed_now: boolean;
  candidates: number; results: Hit[]; preset: string | null;
}
export interface SimilarRes { passage: Hit; model: ModelInfo; results: Hit[] }
export interface Member { id: number; title: string; thinker_id: number; thinker: string; year: number | null; kind: string; work_id?: number; page?: number; printed_page?: string | null; snippet?: string }
export interface Cluster {
  id: number; label: string; terms: string[]; size: number; cohesion: number; cross_thinker: boolean;
  composition: { thinker_id: number; name: string; n: number }[]; members: Member[]; more: number;
}
export interface MapPoint { id: number; x: number; y: number; cluster: number; thinker_id: number; label: string; year: number | null; page: number | null }
export interface Clusters {
  level: 'works' | 'passages'; k: number; default_k?: number; model: ModelInfo; thinkers: { id: number; name: string }[];
  clusters: Cluster[]; points: MapPoint[]; sampled?: { shown: number; of: number };
}
export interface Voices {
  model: ModelInfo; thinkers: { id: number; name: string }[]; matrix: number[][];
  nearest: Record<string, { thinker_id: number; name: string; score: number }[]>;
}
export interface Concept { term: string; slug: string; count: number; passages: number; works: number; score: number; thinkers: { name: string; n: number }[] }
export interface Concepts { thinker_id: number | null; scope: { passages: number; of: number }; concepts: Concept[] }
export interface RelationItem {
  target: string; cue: string; sentence: string; passage_id: number; work_id: number; work: string; year: number | null;
  page: number; printed_page: string | null; method: 'rules' | 'llm'; confidence: number;
}
export interface Relation { label: string; count: number; targets: number; items: RelationItem[]; by_target: { target: string; n: number }[] }
export interface Side { id: number; work_id: number; work: string; year: number | null; page: number; printed_page: string | null; text: string; highlight: Highlight }
export interface Tension {
  id: string; early: Side; late: Side; similarity: number; cue_strength: number; year_gap: number; score: number;
  kind: 'contradiction' | 'shift' | 'qualification'; cues: string[]; explanation: string; judged_by: 'ai' | 'rules'; ai: AIMeta;
}
export interface Position { id: number; work_id: number; work: string; year: number | null; page: number; printed_page: string | null; sentence: string; text: string; role: string }
export interface Debate {
  number: number; label: string; years: number[]; positions: Position[]; passages: number; tensions: number; shifts: number;
  moved: boolean; from: Position | null; to: Position | null; kinds: Record<string, number>;
}
export interface ResearchChange { debate: number; debate_label: string; hypothesis_id: number | null; statement: string; closer_to: string; similarity: number; message: string }
export interface Ideas {
  thinker: { id: number; name: string }; model: ModelInfo; relations: Record<'defines' | 'criticizes' | 'builds_on' | 'answers', Relation>;
  relations_ai: AIMeta; debates: Debate[]; summary: { debates: number; positions: number; works: number; shifts: number };
  research_changes: { available: boolean; items: ResearchChange[]; note: string }; tensions: Tension[]; concepts: Concept[];
}
export interface SearchParams {
  q?: string; preset?: string; anchor?: number; weight?: number; thinkers?: number[]; yearFrom?: string; yearTo?: string; kinds?: string[];
}
