export type Kind = 'article' | 'chapter' | 'book' | 'thesis' | 'magazine' | 'interview' | 'podcast' | 'other';
export type Location = 'in_text' | 'footnote' | 'endnote' | 'reference_list';
export type Form = 'explicit' | 'parenthetical' | 'not_named';
export type Engagement = 'central' | 'substantive' | 'supporting' | 'passing' | 'not_assessed';

export const KINDS: Kind[] = ['article', 'chapter', 'book', 'thesis', 'magazine', 'interview', 'podcast', 'other'];
export const LOCATIONS: Location[] = ['in_text', 'footnote', 'endnote', 'reference_list'];
export const FORMS: Form[] = ['explicit', 'parenthetical', 'not_named'];
export const LOC_LABEL: Record<string, string> = { in_text: 'in the text', footnote: 'footnotes', endnote: 'endnotes', reference_list: 'reference list' };
export const FORM_LABEL: Record<string, string> = { explicit: 'explicit', parenthetical: 'parenthetical', not_named: 'not named' };

export interface Health { ok: boolean; db: string; llm: { provider: string; model: string | null } }
export interface IngestReport { thinkers: number; works_added: number; works_skipped: number; events: number; errors: string[] }
export interface ThinkerSummary { id: number; name: string; works: number; events: number; persons: number; year_from: number | null; year_to: number | null }
export interface ThinkerStats {
  id: number; name: string; works: number; pages: number; events: number; persons: number; references: number;
  unresolved: number; low_confidence: number; year_from: number | null; year_to: number | null;
  kinds: Record<string, number>; locations: Record<string, number>; forms: Record<string, number>;
  last_extraction: { at: string; method: string; cost_usd: number } | null;
}
export interface WorkSummary { id: number; title: string; year: number | null; kind: Kind; filename: string; pages: number; events: number; persons: number }
export interface WorkDetail { id: number; thinker_id: number; thinker: string; title: string; year: number | null; kind: Kind; filename: string; pages: number }
export interface PageData { work_id: number; page: number; printed_page: string | null; text: string }

export interface UPerson {
  id: number; name: string; events: number; texts: number; first_year: number | null; last_year: number | null;
  works_cited: number; deepest: Engagement; locations: Record<string, number>; forms: Record<string, number>;
}
export interface Universe {
  thinker: { id: number; name: string; texts: number };
  totals: { persons: number; events: number; shown: number };
  persons: UPerson[];
}
export interface LedgerEvent {
  id: number; page: number; printed_page: string | null; location: Location; form: Form; marker: string | null;
  snippet: string; note_text: string | null; confidence: number; method: string; cited_work_id: number | null;
  status: 'auto' | 'confirmed' | 'rejected' | 'corrected';
}
export interface Ledger {
  thinker: { id: number; name: string }; person: { id: number; name: string; variants: string[] };
  events: number; places: number; texts: number;
  locations: Record<string, number>; forms: Record<string, number>;
  cited_works: { id: number; title: string; year: number | null; events: number; texts: number; engagement: Engagement }[];
  unattributed_events: number;
  citing_texts: { work_id: number; title: string; year: number | null; kind: Kind; events: LedgerEvent[] }[];
}
export interface SearchResult { work_id: number; title: string; year: number | null; kind: Kind; thinker_id: number; thinker: string; page: number; printed_page: string | null; snippet: string }
export interface SearchResponse { q: string; total: number; results: SearchResult[] }
export interface ExtractResult { events: number; llm_calls: number; cost_usd: number; method: string }

export interface Filters {
  min_events: number; top: number; rank: 'events' | 'texts'; self: boolean;
  year_from: string; year_to: string;
  kinds: string[]; locations: string[]; forms: string[]; // empty = all
}
export const defaultFilters: Filters = { min_events: 1, top: 60, rank: 'events', self: false, year_from: '', year_to: '', kinds: [], locations: [], forms: [] };

export function surname(name: string): string {
  const s = name.split(',')[0].trim();
  return s || name;
}

// ---- Integrations
export type SourceStatus = 'ready' | 'needs_key' | 'disabled' | 'offline' | string;
export interface SettingView { key: string; label: string; secret: boolean; help: string; value: string; set: boolean; from_env: boolean }
export interface SourceInfo {
  name: string; label: string; description: string; homepage: string; capabilities: string[];
  status: SourceStatus; local: boolean; needs_key: boolean; settings: SettingView[];
}
export interface IntegrationsState { offline: boolean; contact_email_set: boolean; settings: SettingView[]; sources: SourceInfo[] }
export interface TestResult { ok: boolean; status: SourceStatus; detail?: string }

export interface ExtWork {
  title: string; source: string; id: string | null; doi: string | null; authors: string[]; year: number | null;
  venue: string | null; kind: string | null; abstract: string | null; url: string | null; cited_by_count: number | null;
  oa_url: string | null; ids: Record<string, string>; extra: Record<string, unknown> & {
    sources?: string[]; is_influential?: boolean; contexts?: string[]; match_score?: number;
  };
  match_score?: number;
}
export interface ExtAuthor {
  name: string; source: string; id: string | null; orcid: string | null; affiliation: string | null; works_count: number | null;
  cited_by_count: number | null; years: string | null; url: string | null; ids: Record<string, string>;
}
export interface OALink { url: string; source: string; kind: string; version: string | null; license: string | null; host: string | null }
export interface DiscoverResponse {
  q: string; results: ExtWork[]; errors: Record<string, string>; sources?: string[];
  verified?: boolean; oa?: OALink[]; found_in?: string[];
}
export interface AuthorsResponse { q: string; results: ExtAuthor[]; errors: Record<string, string> }
export interface GraphResponse { source: string; id: string; direction: string; results: ExtWork[] }
export interface OAResponse { links: OALink[]; errors: Record<string, string> }
export interface HarvestReport { thinkers: number; works_added: number; works_skipped: number; events: number; errors: string[]; work_id: number | null; thinker_id: number; url: string; errors_by_url: Record<string, string> }
export interface ExtLink { source: string; value: string; url: string | null; data: Record<string, unknown> | null }

export interface AIStatus {
  provider: string; model: string | null; bulk_model: string | null; available: boolean; free: boolean;
  embeddings: { model: string; semantic: boolean; note: string };
}
/** Result metadata every AI-assisted endpoint returns, so the UI can label how an answer was made. */
export interface AIMeta { method: 'llm' | 'heuristic'; provider: string; model: string | null; cost_usd: number; note: string }
