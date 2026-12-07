import { useEffect, useMemo, useState } from 'react';
import { api } from './api';
import type { ExtractResult, Filters, Health, ThinkerStats, Universe as U, WorkSummary } from './types';
import { defaultFilters, FORMS, FORM_LABEL, KINDS, LOCATIONS, LOC_LABEL, surname } from './types';
import { AiTag, Chip, ErrorNote, ReaderTarget, useDemo } from './common';
import UniverseChart from './UniverseChart';
import PeopleTable from './PeopleTable';
import TextsTab from './TextsTab';
import LedgerDrawer from './LedgerDrawer';
import { THINKER_TABS } from './features/registry';
import { ShareButton } from './features/collab';
import { SaveViewButton } from './features/ui';

function ChipRow({ label, keys, labels, counts, sel, onChange }: {
  label: string; keys: string[]; labels?: Record<string, string>; counts: Record<string, number>; sel: string[]; onChange: (v: string[]) => void;
}) {
  const eff = sel.length ? sel : keys;
  const toggle = (k: string) => {
    const s = new Set(eff);
    if (s.has(k)) s.delete(k); else s.add(k);
    if (s.size === 0) return;
    onChange(s.size === keys.length ? [] : keys.filter((x) => s.has(x)));
  };
  return (
    <div className="chiprow">
      <span className="rowlabel">{label}</span>
      {keys.map((k) => <Chip key={k} label={labels?.[k] || k + 's'} count={counts[k] || 0} on={eff.includes(k)} onClick={() => toggle(k)} />)}
    </div>
  );
}

export default function ThinkerPage({ id, tab, openReader }: { id: number; tab: string; openReader: (t: ReaderTarget) => void }) {
  const demo = useDemo();
  const [stats, setStats] = useState<ThinkerStats | null>(null);
  const [uni, setUni] = useState<U | null>(null);
  const [works, setWorks] = useState<WorkSummary[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [filters, setFilters] = useState<Filters>(defaultFilters);
  const [err, setErr] = useState<unknown>(null);
  const [ledgerId, setLedgerId] = useState<number | null>(null);
  const [useLlm, setUseLlm] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [extractRes, setExtractRes] = useState<ExtractResult | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => { api.health().then(setHealth).catch(() => {}); }, []);
  useEffect(() => { setLedgerId(null); setFilters(defaultFilters); }, [id]);
  useEffect(() => {
    api.thinker(id).then(setStats).catch(setErr);
    api.works(id).then(setWorks).catch(setErr);
  }, [id, version]);
  useEffect(() => {
    const t = setTimeout(() => { api.universe(id, filters).then((u) => { setUni(u); setErr(null); }).catch(setErr); }, 200);
    return () => clearTimeout(t);
  }, [id, filters, version]);

  const set = (p: Partial<Filters>) => setFilters((f) => ({ ...f, ...p }));
  const reextract = async () => {
    setExtracting(true); setExtractRes(null);
    try { setExtractRes(await api.extract(id, useLlm)); setVersion((v) => v + 1); } catch (e) { setErr(e); }
    setExtracting(false);
  };

  const llmOn = !!health && health.llm.provider !== 'none';
  const sn = stats ? surname(stats.name) : '';
  const tabs: [string, string][] = [['universe', 'Universe'], ['people', 'People'], ['texts', 'Texts'], ...THINKER_TABS.map((t): [string, string] => [t.key, t.label])];
  const extra = THINKER_TABS.find((t) => t.key === tab);

  const statsLine = useMemo(() => stats && [
    `${stats.events.toLocaleString()} citation events`, `${stats.persons.toLocaleString()} persons`, `${stats.works} texts`,
    `${stats.references} reference-list entries`, `${stats.unresolved} unresolved`, `${stats.low_confidence} low-confidence`,
  ].join(' · '), [stats]);

  return (
    <div className="page wide">
      <div className="eyebrow">Outward from the texts we hold</div>
      <h1>{stats?.name || '…'}</h1>
      <p className="statsline">{statsLine} <AiTag title="Event counts come from automatic extraction; low-confidence = confidence below 0.6." /></p>
      <div className="extractrow">
        <span className="muted">
          {stats?.last_extraction ? `last extracted ${stats.last_extraction.at.slice(0, 10)} · ${stats.last_extraction.method} · $${stats.last_extraction.cost_usd.toFixed(2)}` : 'not extracted yet'}
          
        </span>
        <span className="spacer" />
        {!demo && extractRes && <span className="muted">{extractRes.events} events · {extractRes.llm_calls} LLM calls · ${extractRes.cost_usd.toFixed(2)} · {extractRes.method}</span>}
        {!demo && llmOn && <label className="inline"><input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} /> use LLM</label>}
        {!demo && <button className="btn" onClick={reextract} disabled={extracting}>{extracting ? 'Extracting…' : 'Re-extract'}</button>}
      </div>
      <ErrorNote e={err} />

      <div className="filterbar">
        <label className="inline">At least <input type="number" min={1} value={filters.min_events} onChange={(e) => set({ min_events: Math.max(1, Number(e.target.value) || 1) })} /> events</label>
        <label className="inline"><input type="checkbox" checked={filters.self} onChange={(e) => set({ self: e.target.checked })} /> Self-citations</label>
        <label className="inline">Top <input type="number" min={1} max={500} value={filters.top} onChange={(e) => set({ top: Math.max(1, Number(e.target.value) || 60) })} /></label>
        <label className="inline">Rank by <select value={filters.rank} onChange={(e) => set({ rank: e.target.value as Filters['rank'] })}><option value="events">Events</option><option value="texts">Texts citing</option></select></label>
        <label className="inline">Years <input type="number" placeholder="from" value={filters.year_from} onChange={(e) => set({ year_from: e.target.value })} /> – <input type="number" placeholder="to" value={filters.year_to} onChange={(e) => set({ year_to: e.target.value })} /></label>
        <button className="link" onClick={() => setFilters(defaultFilters)}>Reset</button>
        <span className="spacer" />
        <SaveViewButton kind="universe" state={filters as unknown as Record<string, unknown>} />
        {uni && <ShareButton kind="universe" title={`Whom ${sn} cites`} getSnapshot={() => uni} />}
      </div>
      {stats && (
        <>
          <ChipRow label="Texts" keys={KINDS} counts={stats.kinds} sel={filters.kinds} onChange={(v) => set({ kinds: v })} />
          <ChipRow label="Where" keys={LOCATIONS} labels={LOC_LABEL} counts={stats.locations} sel={filters.locations} onChange={(v) => set({ locations: v })} />
          <ChipRow label="How" keys={FORMS} labels={FORM_LABEL} counts={stats.forms} sel={filters.forms} onChange={(v) => set({ forms: v })} />
        </>
      )}

      <div className="tabs">
        {tabs.map(([k, l]) => <a key={k} href={`#/thinker/${id}/${k}`} className={tab === k ? 'active' : ''}>{l}</a>)}
      </div>

      {tab === 'universe' && <UniverseChart data={uni} onSelect={setLedgerId} selectedId={ledgerId} rank={filters.rank} />}
      {tab === 'people' && <PeopleTable data={uni} onSelect={setLedgerId} />}
      {tab === 'texts' && <TextsTab works={works} openReader={openReader} />}
      {extra && <extra.component thinkerId={id} stats={stats} universe={uni} filters={filters} openLedger={setLedgerId} openReader={openReader} />}

      {ledgerId != null && (
        <LedgerDrawer thinkerId={id} personId={ledgerId} filters={filters} surnameOfThinker={sn} version={version}
          onClose={() => setLedgerId(null)} openReader={openReader} />
      )}
    </div>
  );
}
