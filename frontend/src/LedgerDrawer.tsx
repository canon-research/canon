import { bundlesApi } from './features/bundles/api';
import { useEffect, useState } from 'react';
import { api } from './api';
import type { ExtAuthor, ExtLink, ExtWork, Filters, Ledger, LedgerEvent, OALink } from './types';
import { FORM_LABEL, LOC_LABEL, surname } from './types';
import { AiTag, Chip, ConfPill, ErrorNote, ReaderTarget, useDemo } from './common';
import { OaLinks, SourceErrors, authorsLabel } from './Discover';
import { EngagementBlock, ExplainCitation } from './features/engagement/DrawerParts';

function Highlight({ text, term }: { text: string; term: string }) {
  if (!term) return <>{text}</>;
  const re = new RegExp(`(${term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'ig');
  return <>{text.split(re).map((p, i) => (i % 2 ? <mark key={i}>{p}</mark> : <span key={i}>{p}</span>))}</>;
}

const LINK_LABEL: Record<string, string> = { doi: 'DOI', openalex: 'OpenAlex', orcid: 'ORCID', semantic_scholar: 'Semantic Scholar' };
function linkUrl(l: ExtLink): string | null {
  if (l.url) return l.url;
  if (l.source === 'doi') return `https://doi.org/${l.value}`;
  if (l.source === 'orcid') return `https://orcid.org/${l.value}`;
  if (l.source === 'openalex') return `https://openalex.org/${l.value}`;
  return null;
}
function LinkBadges({ links }: { links: ExtLink[] }) {
  return <>{links.map((l) => {
    const u = linkUrl(l);
    const label = LINK_LABEL[l.source] ?? l.source;
    return u ? <a key={l.source} className="tag doi" href={u} target="_blank" rel="noreferrer" title={l.value}>{label}</a> : <span key={l.source} className="tag" title={l.value}>{label}</span>;
  })}</>;
}

function CitedWorkEnrich({ id, title, year }: { id: number; title: string; year: number | null }) {
  const [links, setLinks] = useState<ExtLink[]>([]);
  const [mode, setMode] = useState<'' | 'match' | 'oa'>('');
  const [cands, setCands] = useState<{ results: ExtWork[]; errors: Record<string, string> } | null>(null);
  const [oa, setOa] = useState<{ links: OALink[]; errors: Record<string, string> } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api.links('cited_work', id).then(setLinks).catch(() => undefined); }, [id]);
  const doi = links.find((l) => l.source === 'doi')?.value;

  const match = async () => {
    if (mode === 'match') { setMode(''); return; }
    setMode('match'); setErr(null);
    if (!cands) try { setCands(await api.citedWorkCandidates(id)); } catch (e) { setErr(e); }
  };
  const findOa = async () => {
    if (mode === 'oa') { setMode(''); return; }
    setMode('oa'); setErr(null);
    if (!oa) try { setOa(await api.findOA({ doi: doi ?? links.map((l) => (l.data as { doi?: string } | null)?.doi).find(Boolean), title, year })); } catch (e) { setErr(e); }
  };
  const link = async (w: ExtWork) => {
    try {
      const value = w.id || w.doi;
      if (!value) return;
      setLinks(await api.putLink('cited_work', id, { source: w.source, value, url: w.doi ? `https://doi.org/${w.doi}` : w.url, data: w }));
      if (w.doi) setLinks(await api.putLink('cited_work', id, { source: 'doi', value: w.doi, url: `https://doi.org/${w.doi}`, data: w }));
    } catch (e) { setErr(e); }
  };

  return (
    <div className="enrich">
      <div className="link-row">
        <LinkBadges links={links} />
        <button className="link small" onClick={match}>{mode === 'match' ? 'Hide matches' : 'Match'}</button>
        <button className="link small" onClick={findOa}>{mode === 'oa' ? 'Hide' : 'Find open-access copy'}</button>
      </div>
      <ErrorNote e={err} />
      {mode === 'match' && !cands && !err && <span className="muted small">Searching…</span>}
      {mode === 'match' && cands && (
        <div>
          {cands.results.length === 0 && <div className="muted small">No candidates found.</div>}
          {cands.results.slice(0, 4).map((w, i) => {
            const linked = links.some((l) => l.source === w.source && l.value === (w.id || w.doi));
            return (
              <div key={i} className="cand">
                <span className={'pill ' + ((w.match_score ?? 0) >= 0.7 ? 'green' : (w.match_score ?? 0) >= 0.4 ? 'amber' : 'red')} title="Match score">{(w.match_score ?? 0).toFixed(2)}</span>
                <div className="cand-main">
                  <div className="cw-title small">{w.title}</div>
                  <div className="muted small">{[authorsLabel(w.authors), w.year, w.venue, w.source].filter(Boolean).join(' · ')}</div>
                </div>
                <button className="btn sm" disabled={linked || !(w.id || w.doi)} onClick={() => link(w)}>{linked ? 'Linked' : 'Link'}</button>
              </div>
            );
          })}
          <SourceErrors errors={cands.errors} />
        </div>
      )}
      {mode === 'oa' && !oa && !err && <span className="muted small">Looking…</span>}
      {mode === 'oa' && oa && <OaLinks links={oa.links} errors={oa.errors} />}
    </div>
  );
}

function PersonEnrich({ id }: { id: number }) {
  const [links, setLinks] = useState<ExtLink[]>([]);
  const [cands, setCands] = useState<{ results: ExtAuthor[]; errors: Record<string, string> } | null>(null);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { setLinks([]); setCands(null); setOpen(false); api.links('person', id).then(setLinks).catch(() => undefined); }, [id]);
  const toggle = async () => {
    setOpen(!open); setErr(null);
    if (!open && !cands) try { setCands(await api.personCandidates(id)); } catch (e) { setErr(e); }
  };
  const link = async (a: ExtAuthor) => {
    try {
      let l = links;
      if (a.id) l = await api.putLink('person', id, { source: a.source, value: a.id, url: a.url, data: a });
      if (a.orcid) l = await api.putLink('person', id, { source: 'orcid', value: a.orcid, url: `https://orcid.org/${a.orcid}`, data: a });
      setLinks(l);
    } catch (e) { setErr(e); }
  };
  return (
    <div className="enrich">
      <div className="link-row">
        <LinkBadges links={links} />
        <button className="link small" onClick={toggle}>{open ? 'Hide author matches' : 'Match author'}</button>
      </div>
      <ErrorNote e={err} />
      {open && !cands && !err && <span className="muted small">Searching…</span>}
      {open && cands && (
        <div>
          {cands.results.length === 0 && <div className="muted small">No candidates found.</div>}
          {cands.results.slice(0, 4).map((a, i) => (
            <div key={i} className="cand">
              <div className="cand-main">
                <div className="cw-title small">{a.name} {a.orcid && <span className="tag">ORCID</span>}</div>
                <div className="muted small">{[a.affiliation, a.works_count != null && `${a.works_count} works`, a.cited_by_count != null && `cited ${a.cited_by_count.toLocaleString()}`, a.source].filter(Boolean).join(' · ')}</div>
              </div>
              <button className="btn sm" disabled={!a.id && !a.orcid} onClick={() => link(a)}>Link</button>
            </div>
          ))}
          <SourceErrors errors={cands.errors} />
        </div>
      )}
    </div>
  );
}

export default function LedgerDrawer({ thinkerId, personId, filters, surnameOfThinker, onClose, openReader, version = 0 }: {
  thinkerId: number; personId: number; filters: Filters; version?: number; surnameOfThinker: string; onClose: () => void; openReader: (t: ReaderTarget) => void;
}) {
  const demo = useDemo();
  const [data, setData] = useState<Ledger | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [open, setOpen] = useState<Set<number>>(new Set());

  useEffect(() => {
    setData(null); setErr(null);
    api.ledger(thinkerId, personId, filters).then((d) => { setData(d); setOpen(new Set(d.citing_texts.slice(0, 1).map((c) => c.work_id))); }).catch(setErr);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [thinkerId, personId, JSON.stringify(filters), version]);

  useEffect(() => {
    const f = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', f);
    return () => window.removeEventListener('keydown', f);
  }, [onClose]);

  const act = async (ev: LedgerEvent, status: 'confirmed' | 'rejected') => {
    try {
      const upd = await api.patchEvent(ev.id, { status });
      setData((d) => d && { ...d, citing_texts: d.citing_texts.map((c) => ({ ...c, events: c.events.map((e) => (e.id === ev.id ? { ...e, ...upd, status } : e)) })) });
    } catch (e) { setErr(e); }
  };

  const sn = data ? surname(data.person.name) : '';
  const allOpen = data ? open.size === data.citing_texts.length : false;

  return (
    <aside className="drawer">
      <div className="drawer-head">
        <div>
          <div className="eyebrow">Citation ledger</div>
          <div className="drawer-name">{data?.person.name || '…'}</div>
        </div>
        <button className="x" onClick={onClose} aria-label="Close">✕</button>
      </div>
      <ErrorNote e={err} />
      {data && (
        <div className="drawer-body">
          <p className="summary">{surnameOfThinker} cites {sn}: <b>{data.events} events</b> in {data.places} places · {data.texts} texts <AiTag /></p>
          {!demo && <PersonEnrich id={data.person.id} />}
          {data.person.variants.length > 0 && <p className="muted small">Also matched as: {data.person.variants.join(', ')}</p>}

          <EngagementBlock thinkerId={thinkerId} personId={personId} ledgerWorks={data.cited_works} unattributed={data.unattributed_events}
            openReader={openReader} version={version}
            extra={(w) => (!demo && w.title ? <CitedWorkEnrich id={w.id} title={w.title} year={w.year} /> : null)} />

          <div className="chiprow tight">
            {Object.entries(data.locations).map(([k, n]) => <Chip key={k} on label={LOC_LABEL[k] || k} count={n} />)}
            {Object.entries(data.forms).map(([k, n]) => <Chip key={k} on label={FORM_LABEL[k] || k} count={n} />)}
          </div>

          <p className="muted small">
            {data.citing_texts.length - open.size} of {data.citing_texts.length} texts furled ·{' '}
            <button className="link" onClick={() => setOpen(allOpen ? new Set() : new Set(data.citing_texts.map((c) => c.work_id)))}>{allOpen ? 'furl all' : 'unfurl all'}</button>
          </p>

          {data.citing_texts.map((t) => {
            const isOpen = open.has(t.work_id);
            return (
              <div key={t.work_id} className="ct">
                <button className="ct-head" onClick={() => setOpen((s) => { const n = new Set(s); if (n.has(t.work_id)) n.delete(t.work_id); else n.add(t.work_id); return n; })}>
                  <span className="caret">{isOpen ? '▾' : '▸'}</span>
                  <span className="ct-title">{t.title} <span className="muted">{t.year ?? ''}</span></span>
                  <span className="muted small">{t.events.length} ev</span>
                </button>
                {isOpen && t.events.map((e) => (
                  <div key={e.id} className={'ev ' + e.status}>
                    <div className="ev-meta">
                      <button className="link pg" onClick={() => openReader({ workId: t.work_id, page: e.page })} title="Open in reader">p. {e.printed_page ?? e.page}</button>
                      <span className="tag">{LOC_LABEL[e.location] || e.location}</span>
                      <span className="tag">{FORM_LABEL[e.form] || e.form}</span>
                      {e.marker && <span className="tag">note {e.marker}</span>}
                      {e.status !== 'auto' && <span className={'tag st ' + e.status}>{e.status}</span>}
                    </div>
                    <blockquote><Highlight text={e.snippet} term={sn} /></blockquote>
                    {e.note_text && <div className="note"><Highlight text={e.note_text} term={sn} /></div>}
                    <div className="ev-foot">
                      <ConfPill c={e.confidence} /><span className="tag">{e.method}</span>
                      <span className="spacer" />
                      {!demo && <>
                      {(e.location === 'footnote' || e.location === 'endnote') && (
                        <button className="btn sm" title="Make a reading bundle from this note: what it cites, who else cites it, and the critiques"
                          onClick={() => bundlesApi.fromFootnote(e.id).then((b) => { window.location.hash = `#/bundles/${b.id}`; })}>Bundle</button>
                      )}
                      <button className={'btn sm ok' + (e.status === 'confirmed' ? ' active' : '')} onClick={() => act(e, 'confirmed')} title="Confirm">✓</button>
                      <button className={'btn sm no' + (e.status === 'rejected' ? ' active' : '')} onClick={() => act(e, 'rejected')} title="Reject">✕</button>
                      </>}
                    </div>
                    <div className="ev-explain"><ExplainCitation eventId={e.id} /></div>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      )}
      {!data && !err && <p className="muted pad">Loading…</p>}
    </aside>
  );
}
