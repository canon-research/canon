import { useEffect, useState } from 'react';
import { api } from '../../api';
import { ErrorNote, useDemo } from '../../common';
import type { ThinkerSummary, WorkSummary } from '../../types';
import { AiMetaTag, Empty, useAction, useLoad } from '../ui';
import type { PageProps } from '../registry';
import { Bundle, bundlesApi, BundleSummary, FootnoteOpt, Item, WorkHit } from './api';
import './bundles.css';

const ORIGIN: Record<string, string> = { manual: 'by hand', footnote: 'from a footnote', search: 'from a search', cohort: 'from a cohort' };
const ACQ: Record<string, string> = { wanted: 'wanted', arrived: 'arrived', being_fetched: 'being fetched', not_found: 'not found' };

export default function BundlesPage({ seg, openReader }: PageProps) {
  const demo = useDemo();
  const sel = Number(seg[1]) || 0;
  const { data: list, err, reload } = useLoad(() => bundlesApi.list(), []);
  const [creating, setCreating] = useState(false);
  const active = sel || (list && list.length ? list[0].id : 0);
  const go = (id: number) => { window.location.hash = `#/bundles/${id}`; };
  return (
    <div className="page wide">
      <div className="eyebrow">Reading bundles</div>
      <h1>What to read, and what to find</h1>
      <p className="muted">A bundle is a reading list built around a footnote, a search or a cohort: the texts you hold, the works still to find, an outline to read them in, and a count of what you have read.</p>
      <ErrorNote e={err} />
      <div className="bn-layout">
        <div className="bn-rail">
          {!demo && <button className="btn primary" onClick={() => setCreating(true)}>New bundle…</button>}
          {list?.map((b) => <RailCard key={b.id} b={b} on={b.id === active && !creating} onClick={() => { setCreating(false); go(b.id); }} />)}
          {list && list.length === 0 && <div className="muted small">No bundles yet.</div>}
        </div>
        <div>
          {creating && !demo ? <NewBundle onCreated={(b) => { setCreating(false); reload(); go(b.id); }} onCancel={() => setCreating(false)} />
            : active ? <Detail id={active} openReader={openReader} onChanged={reload} onDeleted={() => { reload(); window.location.hash = '#/bundles'; }} />
              : <Empty title="No bundles yet">{demo ? 'The demo has no bundles.' : 'Create one from a footnote to see how it works.'}</Empty>}
        </div>
      </div>
    </div>
  );
}

function RailCard({ b, on, onClick }: { b: BundleSummary; on: boolean; onClick: () => void }) {
  return (
    <button className={'bn-card' + (on ? ' on' : '')} onClick={onClick}>
      <div className="nm">{b.name}</div>
      <div className="row-inline" style={{ marginTop: 3 }}>
        <span className={'pill ' + b.status}>{b.status}</span><span className="muted small">{ORIGIN[b.origin]}</span>
      </div>
      <div className="ct">{b.counts.items} items · {b.counts_line}</div>
      <div className="ct">{b.readings_line}</div>
    </button>
  );
}

function Detail({ id, openReader, onChanged, onDeleted }: { id: number; openReader: PageProps['openReader']; onChanged: () => void; onDeleted: () => void }) {
  const demo = useDemo();
  const { data: b, err, setData, reload } = useLoad(() => bundlesApi.get(id), [id]);
  const { busy, err: aerr, run } = useAction();
  const [note, setNote] = useState('');
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<WorkHit[]>([]);
  const [ext, setExt] = useState('');
  useEffect(() => { setNote(''); setHits([]); setQ(''); }, [id]);
  if (!b) return <div><ErrorNote e={err} /><p className="muted">Loading…</p></div>;
  const upd = async (fn: () => Promise<Bundle>) => { const r = await run('x', fn); if (r) { setData(r); onChanged(); } else reload(); return r; };
  const searchWorks = async () => setHits(await run('s', () => bundlesApi.workSearch(q)) || []);
  const copyPath = () => { navigator.clipboard?.writeText(window.location.origin + b.export_path); setNote('Copied the download path for the ZIP.'); };

  const row = (i: Item) => (
    <div key={i.id} className={'bn-item' + (i.read ? ' read' : '')}>
      <input type="checkbox" checked={i.read} disabled={demo} title="Mark as read" onChange={() => upd(() => bundlesApi.patchItem(b.id, i.id, { read: !i.read }))} />
      <div>
        <div className="t">{i.kind === 'held_work' && i.ref_id ? <button className="link" style={{ textDecoration: 'none', color: 'inherit', textAlign: 'left' }} onClick={() => openReader({ workId: i.ref_id!, page: 1 })}>{i.title}</button> : i.title}</div>
        <div className="muted small">{[i.authors, i.year, i.kind === 'held_work' ? 'held text' : i.kind === 'cited_work' ? 'cited, not held' : 'free citation'].filter(Boolean).join(' · ')}</div>
        {i.note && <div className="muted small">{i.note}</div>}
      </div>
      <div className="ctl">
        <button className={'chip must' + (i.must ? ' on' : '')} disabled={demo} onClick={() => upd(() => bundlesApi.patchItem(b.id, i.id, { must: !i.must }))} title="Must read">{i.must ? 'must' : 'optional'}</button>
        {demo || i.kind === 'held_work' ? <span className={'tag acq-' + i.acquisition}>{ACQ[i.acquisition]}</span> :
          <select value={i.acquisition} onChange={(e) => upd(() => bundlesApi.patchItem(b.id, i.id, { acquisition: e.target.value as Item['acquisition'] }))}>
            {Object.entries(ACQ).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}
        {!demo && <button className="x" title="Remove from the bundle" onClick={() => upd(() => bundlesApi.removeItem(b.id, i.id))}>✕</button>}
      </div>
    </div>
  );
  const sections = b.sections.length ? b.sections : [];
  return (
    <div className="panel" style={{ marginTop: 0 }}>
      <ErrorNote e={err || aerr} />
      <div className="bn-head">
        <h3 style={{ margin: 0, flex: 1 }}>{b.name}</h3>
        <span className={'pill ' + b.status}>{b.status}</span>
        {b.status === 'stale' && !demo && <button className="btn sm primary" disabled={!!busy} onClick={() => upd(() => bundlesApi.rebuild(b.id))}>{busy ? 'Rebuilding…' : 'Rebuild'}</button>}
        {!demo && <button className="btn sm" disabled={!!busy || !b.counts.items} onClick={() => upd(async () => { const r = await bundlesApi.assemble(b.id); setNote(r.ai?.method === 'llm' ? 'Outline grouped by AI.' : 'Outline built from fixed sections (rule-based).'); return r; })}>Assemble</button>}
        {!demo && <button className="x" title="Delete the bundle" onClick={() => { if (window.confirm('Delete this bundle?')) run('d', () => bundlesApi.remove(b.id)).then(onDeleted); }}>✕</button>}
      </div>
      <div className="muted small">{ORIGIN[b.origin]}{b.origin_query ? ` · “${b.origin_query}”` : ''}{b.assembled_at ? ` · assembled ${new Date(b.assembled_at).toLocaleDateString()}` : ' · not assembled yet'}
        {b.status === 'stale' && ' · the corpus has changed since this was built'}</div>
      {b.footnote && <div className="muted small" style={{ marginTop: 4 }}>Footnote {b.footnote.marker} on page {b.footnote.page}: {b.footnote.note_text?.replace(/\*/g, '')}</div>}
      <div className="bn-lines"><b>{b.counts_line}</b><span>{b.readings_line}</span></div>
      <div className="row-inline">
        {!demo && <>
          <a className="btn sm" href={bundlesApi.exportUrl(b.id, 'zip')} download>Download texts (ZIP)</a>
          <a className="btn sm" href={bundlesApi.exportUrl(b.id, 'markdown')} download>Reading list (Markdown)</a>
          <a className="btn sm" href={bundlesApi.exportUrl(b.id, 'bibtex')} download>BibTeX</a>
          <button className="btn sm" onClick={copyPath}>Copy path</button></>}
        {note && <span className="muted small">{note}</span>}{b.ai && <AiMetaTag meta={b.ai} />}
      </div>
      {sections.map((s) => (
        <div key={s.index} className="bn-sec"><h4><span className="num">{s.index}</span>{s.title} <span className="muted small">{s.items.length} item{s.items.length === 1 ? '' : 's'}</span></h4>
          {s.items.length ? s.items.map(row) : <div className="muted small">None found in the corpus.</div>}</div>
      ))}
      {b.unplaced.length > 0 && <div className="bn-sec"><h4>Not yet placed in the outline</h4>{b.unplaced.map(row)}<div className="muted small">Press Assemble to place them.</div></div>}
      {!demo && (
        <div className="bn-sec"><h4>Add to this bundle</h4>
          <div className="row-inline"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search held texts by title or author" onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); searchWorks(); } }} />
            <button className="btn sm" onClick={searchWorks}>Search</button></div>
          {hits.map((h) => <div key={h.id} className="bn-hit"><button className="btn sm" onClick={() => upd(() => bundlesApi.addItem(b.id, { kind: 'held_work', work_id: h.id }))}>Add</button><span>{h.title} <span className="muted">{h.thinker}, {h.year}</span></span></div>)}
          <div className="row-inline" style={{ marginTop: 8 }}><input style={{ width: 360 }} value={ext} onChange={(e) => setExt(e.target.value)} placeholder="Or a work you don't hold: a free citation" />
            <button className="btn sm" disabled={!ext.trim()} onClick={() => upd(async () => { const r = await bundlesApi.addItem(b.id, { kind: 'external', title: ext }); setExt(''); return r; })}>Add as wanted</button></div>
        </div>)}
    </div>
  );
}

function NewBundle({ onCreated, onCancel }: { onCreated: (b: Bundle) => void; onCancel: () => void }) {
  const { data: thinkers } = useLoad<ThinkerSummary[]>(() => api.thinkers(), []);
  const { busy, err, run } = useAction();
  const [tid, setTid] = useState(0);
  const [works, setWorks] = useState<WorkSummary[]>([]);
  const [wid, setWid] = useState(0);
  const [fns, setFns] = useState<FootnoteOpt[]>([]);
  const [name, setName] = useState('');
  const [search, setSearch] = useState('');
  useEffect(() => { if (!tid) return; api.works(tid).then((w) => { setWorks(w); setWid(0); setFns([]); }); }, [tid]);
  useEffect(() => { if (wid) bundlesApi.footnotes(wid).then(setFns); }, [wid]);
  const make = async (fn: () => Promise<Bundle>) => { const b = await run('make', fn); if (b) onCreated(b); };
  return (
    <div className="panel bn-new" style={{ marginTop: 0 }}>
      <ErrorNote e={err} />
      <h3>New bundle from a footnote</h3>
      <p className="muted small">Pick a thinker, then one of their texts, then a footnote. The bundle holds the citing text, what the note cites, who else cites it, critiques, and texts from before and after.</p>
      <div className="row">
        <label>Thinker<select value={tid} onChange={(e) => setTid(Number(e.target.value))}><option value={0}>Choose…</option>{thinkers?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
        <label>Text<select value={wid} disabled={!tid} onChange={(e) => setWid(Number(e.target.value))}><option value={0}>Choose…</option>{works.map((w) => <option key={w.id} value={w.id}>{w.year} · {w.title}</option>)}</select></label>
      </div>
      {wid > 0 && fns.length === 0 && <div className="muted small">This text has no footnotes that cite anything.</div>}
      <div className="fnlist">{fns.map((f) => (
        <div key={f.event_id} className="fnrow"><span className="muted">p. {f.page}{f.marker ? ` · n. ${f.marker}` : ''}</span><span className="small">{f.note_text.slice(0, 220)}</span>
          <button className="btn sm" disabled={!!busy} onClick={() => make(() => bundlesApi.fromFootnote(f.event_id))}>Build bundle</button></div>))}</div>
      <hr />
      <h3>Or start a manual bundle, or one from a search</h3>
      <div className="row"><label>Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Rent and the land market" /></label>
        <button className="btn" disabled={!name.trim() || !!busy} onClick={() => make(() => bundlesApi.create(name))}>Create empty bundle</button></div>
      <div className="row"><label>Search the held texts<input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="e.g. enclosure" /></label>
        <button className="btn" disabled={!search.trim() || !!busy} onClick={() => make(() => bundlesApi.fromSearch(search))}>Bundle the texts that match</button></div>
      <button className="btn sm" onClick={onCancel}>Cancel</button>
    </div>
  );
}
