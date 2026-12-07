import { Fragment, useEffect, useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { Evidence, Options, Paper, RunEntity, triageApi } from './api';
import { COLORS, shortName } from './util';

export type SortKey = { col: string; dir: 1 | -1 };

export function DistBar({ w, c }: { w: number[]; c?: number[] }) {
  const tot = w.reduce((a, b) => a + b, 0) || 1;
  return (
    <span className="tri-dist" title={w.map((x, i) => `${x} works${c ? `, ${c[i]} citations` : ''}`).join(' · ')}>
      <span className="tri-stack">{w.map((x, i) => x > 0 && <i key={i} style={{ width: `${(100 * x) / tot}%`, background: COLORS[i % COLORS.length] }} />)}</span>
      <span className="tri-nums">{w.join(' · ')}</span>
    </span>
  );
}

function EvidenceCards({ runId, paper, entities }: { runId: number; paper: Paper; entities: RunEntity[] }) {
  const [ev, setEv] = useState<Evidence | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { triageApi.evidence(runId, paper.ref).then(setEv).catch(setErr); }, [runId, paper.ref]);
  return (
    <div className="tri-evidence">
      <ErrorNote e={err} />
      {paper.judgment && (
        <div className="small"><span className="ai" title="Judged against your research question">{paper.judgment.method === 'llm' ? 'AI' : 'rules'}</span>{' '}
          {paper.judgment.relevant ? 'Relevant' : 'Not relevant'} (score {paper.judgment.score.toFixed(2)}): {paper.judgment.reason}</div>
      )}
      {paper.doi && <div className="small muted">DOI {paper.doi}{paper.venue ? ` · ${paper.venue}` : ''}</div>}
      <div className="tri-cards">
        {(ev?.cards || entities.map((e) => ({ entity: '', label: e.label, works: [] as Evidence['cards'][0]['works'] }))).map((card, i) => {
          const byPerson = new Map<string, typeof card.works>();
          card.works.forEach((w) => byPerson.set(w.person, [...(byPerson.get(w.person) || []), w]));
          return (
            <div key={i} className="tri-card" style={{ borderTopColor: COLORS[i % COLORS.length] }}>
              <h4>{card.label} <span className="muted">· {paper.w[i]} work{paper.w[i] === 1 ? '' : 's'} cited · {paper.c[i]} citation{paper.c[i] === 1 ? '' : 's'}</span></h4>
              {card.works.length === 0 && <div className="muted small">{ev ? 'Cites nothing by this entity.' : 'Loading…'}</div>}
              {[...byPerson.entries()].map(([person, ws]) => (
                <div key={person} className="small">
                  {byPerson.size > 1 && <b>{person}</b>}
                  {ws.map((w, k) => <div key={k} className="tri-work">{w.title}{w.year ? ` (${w.year})` : ''}{w.cites > 1 && <span className="muted"> ×{w.cites}</span>}</div>)}
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function HarvestButton({ paper, options, onDone }: { paper: Paper; options: Options | null; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [who, setWho] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  if (paper.in_db) return null;
  const go = async () => {
    setBusy(true); setMsg('');
    try {
      const r = await triageApi.harvestPaper(paper.ref, who);
      setMsg(r.work_id ? 'Added to the corpus' : 'Already in the corpus');
      onDone();
    } catch (e) { setMsg(e instanceof Error ? e.message : String(e)); }
    setBusy(false);
  };
  if (!open) return <button className="btn sm" title="Find an open-access copy and add it to a thinker's texts" onClick={(e) => { e.stopPropagation(); setOpen(true); }}>Harvest</button>;
  return (
    <span className="tri-harvest" onClick={(e) => e.stopPropagation()}>
      <input list="tri-thinkers" placeholder="Add to thinker (Surname, Given)" value={who} onChange={(e) => setWho(e.target.value)} />
      <datalist id="tri-thinkers">{(options?.thinkers || []).map((t) => <option key={t.id} value={t.name} />)}</datalist>
      <button className="btn sm primary" disabled={busy || !who.includes(',')} onClick={go}>{busy ? '…' : 'Go'}</button>
      {msg && <span className="small muted">{msg}</span>}
    </span>
  );
}

export function ListView({ runId, papers, entities, sort, setSort, selected, toggle, options, reload, matchedTotal }: {
  runId: number; papers: Paper[]; entities: RunEntity[]; sort: SortKey | null; setSort: (s: SortKey | null) => void;
  selected: Set<string>; toggle: (ref: string) => void; options: Options | null; reload: () => void; matchedTotal: number;
}) {
  const demo = useDemo();
  const [open, setOpen] = useState<string | null>(null);
  const [limit, setLimit] = useState(200);
  const head = (col: string, label: string, title: string, cls = '') => (
    <th className={cls} title={title} onClick={() => setSort(sort?.col === col ? (sort.dir === -1 ? { col, dir: 1 } : null) : { col, dir: -1 })}>
      {label}{sort?.col === col ? (sort.dir === -1 ? ' ↓' : ' ↑') : ''}
    </th>
  );
  return (
    <table className="table tri-table">
      <thead><tr>
        <th />
        <th title="Rank by breadth, then MinW, then balance">#</th>
        {head('title', 'Title', 'Paper title')}
        <th>Authors</th>
        {head('year', 'Yr', 'Publication year', 'num')}
        <th title="How many distinct works of each entity the paper cites, in entity order">Distribution</th>
        {head('balance', 'Balance %', 'How evenly the cited works spread over the entities (100 = perfectly even)', 'num')}
        {head('relevance', 'Relev.', 'Similarity to your research question, 0 to 100', 'num')}
        {head('minw', 'MinW', 'Fewest works cited from any one entity', 'num')}
        {head('thinkers', 'Think.', 'Distinct people whose works the paper cites', 'num')}
        {head('works', 'Wrks', 'Distinct works cited across all entities', 'num')}
        {head('cites', 'Cites', 'Citations across all entities', 'num')}
        <th title="In DB = a text we hold; otherwise an outside paper from the harvested citation graph">In DB</th>
        {!demo && <th />}
      </tr></thead>
      <tbody>
        {papers.slice(0, limit).map((p, i) => (
          <Fragment key={p.ref}>
            <tr className={open === p.ref ? 'open' : ''} onClick={() => setOpen(open === p.ref ? null : p.ref)}>
              <td onClick={(e) => e.stopPropagation()}>{!demo && <input type="checkbox" checked={selected.has(p.ref)} onChange={() => toggle(p.ref)} />}</td>
              <td className="muted num">{i + 1}</td>
              <td className="tri-title">{p.title}{p.judgment && <span className={'tag ' + (p.judgment.relevant ? 'tri-rel' : '')} title={p.judgment.reason}>{p.judgment.relevant ? 'relevant' : 'not relevant'}</span>}</td>
              <td className="muted small">{p.authors.slice(0, 3).map(shortName).join(', ')}{p.authors.length > 3 ? ` +${p.authors.length - 3}` : ''}</td>
              <td className="num">{p.year ?? ''}</td>
              <td><DistBar w={p.w} c={p.c} /></td>
              <td className="num">{p.balance}%</td>
              <td className="num">{p.relevance != null ? Math.round(Math.max(0, p.relevance) * 100) : <span className="muted">–</span>}</td>
              <td className="num"><span className={'tri-minw m' + Math.min(p.minw, 4)}>{p.minw}</span></td>
              <td className="num">{p.thinkers}</td>
              <td className="num">{p.works}</td>
              <td className="num">{p.cites}</td>
              <td>{p.in_db ? <span className="pill green">held</span> : <span className="muted small">external</span>}</td>
              {!demo && <td onClick={(e) => e.stopPropagation()}><HarvestButton paper={p} options={options} onDone={reload} /></td>}
            </tr>
            {open === p.ref && <tr className="tri-expanded"><td colSpan={demo ? 13 : 14}><EvidenceCards runId={runId} paper={p} entities={entities} /></td></tr>}
          </Fragment>
        ))}
        {papers.length > limit && <tr><td colSpan={14} className="muted"><button className="btn sm" onClick={() => setLimit(limit + 300)}>Show 300 more</button> {papers.length - limit} further papers in this view{matchedTotal > papers.length ? '' : ''}</td></tr>}
        {papers.length === 0 && <tr><td colSpan={14} className="muted">No papers match these filters.</td></tr>}
      </tbody>
    </table>
  );
}

export function MatrixView({ runId, papers, entities, histogram, breadthFilter, setBreadthFilter, keys, setKeys }: {
  runId: number; papers: Paper[]; entities: RunEntity[]; histogram: { breadth: number; papers: number }[];
  breadthFilter: number | null; setBreadthFilter: (b: number | null) => void; keys: SortKey[]; setKeys: (k: SortKey[]) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const n = entities.length;
  const maxW = entities.map((_, i) => Math.max(1, ...papers.map((p) => p.w[i])));
  const maxHist = Math.max(1, ...histogram.map((h) => h.papers));
  const click = (col: string) => {
    const cur = keys.find((k) => k.col === col);
    if (!cur) setKeys([...keys, { col, dir: -1 }]);
    else if (cur.dir === -1) setKeys(keys.map((k) => (k.col === col ? { col, dir: 1 } : k)));
    else setKeys(keys.filter((k) => k.col !== col));
  };
  const cmp = (a: Paper, b: Paper) => {
    for (const k of keys) {
      const i = Number(k.col);
      const d = (a.w[i] - b.w[i]) * k.dir * -1;
      if (d) return d;
    }
    return 0;
  };
  const levels = [...new Set(papers.map((p) => p.breadth))].sort((a, b) => b - a);
  return (
    <div>
      <div className="tri-hist">
        <div className="eyebrow">Breadth distribution: how many of the {n} entities a paper cites</div>
        {histogram.map((h) => (
          <button key={h.breadth} className={'tri-hbar' + (breadthFilter === h.breadth ? ' on' : '')} onClick={() => setBreadthFilter(breadthFilter === h.breadth ? null : h.breadth)}
            title={`${h.papers.toLocaleString()} papers cite ${h.breadth} of ${n} entities`}>
            <span className="lab">{h.breadth}/{n}</span>
            <span className="tri-hfill"><i style={{ width: `${(100 * h.papers) / maxHist}%` }} /></span>
            <span className="cnt">{h.papers.toLocaleString()}</span>
          </button>
        ))}
      </div>
      <div className="small muted" style={{ margin: '6px 0' }}>
        {keys.length ? <>Ordered by {keys.map((k, j) => <span key={k.col} className="tag">{j + 1} {shortName(entities[Number(k.col)].label)} {k.dir === -1 ? '↓' : '↑'}</span>)} <button className="btn sm" onClick={() => setKeys([])}>Clear</button></>
          : 'Click entity headers to sort within each breadth group; click several for a multi-key sort.'}
      </div>
      <table className="table tri-table tri-matrix">
        <thead><tr>
          <th>Paper</th>
          {entities.map((e, i) => (
            <th key={e.kind + e.id} className="num" style={{ borderBottomColor: COLORS[i % COLORS.length] }} onClick={() => click(String(i))} title={`${e.label}: works cited. Click to sort.`}>
              {shortName(e.label)}{(() => { const j = keys.findIndex((k) => k.col === String(i)); return j >= 0 ? ` ${j + 1}${keys[j].dir === -1 ? '↓' : '↑'}` : ''; })()}
            </th>
          ))}
          <th className="num" title="Distinct works cited across all entities">Works</th>
          <th className="num" title="Citations across all entities">Cites</th>
        </tr></thead>
        <tbody>
          {levels.map((lv) => {
            const rows = papers.filter((p) => p.breadth === lv).sort(cmp);
            return (
              <Fragment key={lv}>
                <tr className="tri-group"><td colSpan={n + 3}>{lv}/{n} {lv === n ? `Citing all ${n} entities` : `Citing ${lv} of ${n} entities`} <span className="muted">· {rows.length.toLocaleString()} paper{rows.length === 1 ? '' : 's'}</span></td></tr>
                {rows.slice(0, 150).map((p) => (
                  <Fragment key={p.ref}>
                    <tr onClick={() => setOpen(open === p.ref ? null : p.ref)}>
                      <td className="tri-title">{p.title} <span className="muted small">{p.authors.slice(0, 2).map(shortName).join(', ')}{p.year ? ` · ${p.year}` : ''}{p.in_db ? ' · held' : ''}</span></td>
                      {p.w.map((x, i) => (
                        <td key={i} className="num tri-heat" style={{ background: x ? hexA(COLORS[i % COLORS.length], 0.12 + 0.6 * (x / maxW[i])) : undefined }}>{x || ''}</td>
                      ))}
                      <td className="num">{p.works}</td><td className="num">{p.cites}</td>
                    </tr>
                    {open === p.ref && <tr className="tri-expanded"><td colSpan={n + 3}><EvidenceCards runId={runId} paper={p} entities={entities} /></td></tr>}
                  </Fragment>
                ))}
                {rows.length > 150 && <tr><td colSpan={n + 3} className="muted small">{rows.length - 150} more in this group; narrow with the search box.</td></tr>}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function hexA(hex: string, a: number) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a.toFixed(2)})`;
}
