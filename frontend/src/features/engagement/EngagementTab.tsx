import { Fragment, useEffect, useMemo, useState } from 'react';
import { api } from '../../api';
import { ErrorNote, useDemo } from '../../common';
import type { AIStatus } from '../../types';
import { AiMetaTag, Empty, fmtUsd, useLoad } from '../ui';
import type { ThinkerTabProps } from '../registry';
import { engagementApi } from './api';
import { DepthBadge, depthColor, notifyEngagement, RelationTags } from './depth';
import OverrideForm from './OverrideForm';
import SchemaEditor from './SchemaEditor';
import type { HistoryEntry, Overview, RunResult, TableRow } from './types';

function OverviewCard({ ov }: { ov: Overview }) {
  const total = ov.distribution.reduce((a, d) => a + d.works, 0);
  const meth = ov.methods;
  return (
    <div className="panel">
      <div className="eyebrow">Source engagement · {ov.thinker.name} · schema "{ov.schema.name}"</div>
      <div className="eng-big">{ov.works.assessed.toLocaleString()} of {ov.works.total.toLocaleString()} cited works assessed</div>
      <div className="muted small">{ov.persons.assessed} of {ov.persons.total} cited persons assessed · depth of engagement with each cited work</div>
      <div className="distbar" role="img" aria-label="Distribution of cited works by depth of engagement">
        {ov.distribution.map((d) => <i key={d.key} title={`${d.label}: ${d.works}`} style={{ width: `${total ? (d.works / total) * 100 : 0}%`, background: depthColor(ov.schema, d.key) === 'transparent' ? '#3a3f4b' : depthColor(ov.schema, d.key) }} />)}
      </div>
      <div className="distlegend">
        {ov.distribution.map((d) => <span key={d.key}><i style={{ background: depthColor(ov.schema, d.key), borderColor: d.key === 'not_assessed' ? '#8b93a1' : 'transparent', borderStyle: d.key === 'not_assessed' ? 'dashed' : 'solid' }} /><b>{d.works.toLocaleString()}</b> {d.label.toLowerCase()}</span>)}
      </div>
      <h4 style={{ marginTop: 14 }}>Top {ov.top_depth.toLowerCase()} works</h4>
      {ov.top_central.length === 0 && <p className="muted small">No work is judged {ov.top_depth.toLowerCase()} yet.</p>}
      {ov.top_central.map((w) => (
        <div className="topwork" key={w.cited_work_id}>
          <div><span className="t">{w.title}</span> <span className="muted">{w.year ?? ''}</span> · <a href={`#/thinker/${ov.thinker.id}/people`} className="muted">{w.person}</a></div>
          <div className="muted small">{w.events} events in {w.texts} text{w.texts === 1 ? '' : 's'} · {w.summary}</div>
        </div>
      ))}
      <p className="muted small" style={{ marginTop: 10 }}>
        Who judged: {meth.rules || 0} rule-based · {meth.llm || 0} AI · {ov.human} human{ov.last_run ? ` · last run ${ov.last_run.slice(0, 10)}` : ''}
      </p>
      <p className="caveat">{ov.caveat}</p>
    </div>
  );
}

function RunPanel({ thinkerId, ai, onDone }: { thinkerId: number; ai: AIStatus | null; onDone: () => void }) {
  const [useAi, setUseAi] = useState(false);
  const [cap, setCap] = useState(2);
  const [top, setTop] = useState(40);
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [est, setEst] = useState<RunResult | null>(null);
  const [res, setRes] = useState<RunResult | null>(null);
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState<unknown>(null);
  const aiOk = !!ai?.available;
  const body = (dry: boolean) => ({ use_llm: useAi && aiOk, cap_usd: cap, dry_run: dry, top, only_missing: onlyMissing });
  const go = async (dry: boolean) => {
    setBusy(dry ? 'est' : 'run'); setErr(null);
    try {
      const r = await engagementApi.run(thinkerId, body(dry));
      if (dry) setEst(r); else { setRes(r); setEst(null); notifyEngagement(); onDone(); }
    } catch (e) { setErr(e); }
    setBusy('');
  };
  return (
    <div className="panel runbox">
      <h3>Assess engagement</h3>
      <p className="muted small">The rule-based classifier is always available and free: it reads counts, where and how each person is cited, snippet length and cue phrases. With an AI provider it can also read the top passages and write a rationale.</p>
      <div>
        <label className="inline"><input type="checkbox" checked={useAi && aiOk} disabled={!aiOk} onChange={(e) => { setUseAi(e.target.checked); setEst(null); }} /> Use AI for the leading persons {!aiOk && <span className="muted">(no AI provider configured)</span>}</label>
        {useAi && aiOk && <>
          <label className="inline">Top <input type="number" min={1} value={top} onChange={(e) => { setTop(Math.max(1, Number(e.target.value) || 1)); setEst(null); }} /> persons</label>
          <label className="inline">Spending cap $ <input type="number" min={0} step={0.5} value={cap} onChange={(e) => { setCap(Math.max(0, Number(e.target.value) || 0)); setEst(null); }} /></label>
        </>}
        <label className="inline"><input type="checkbox" checked={onlyMissing} onChange={(e) => setOnlyMissing(e.target.checked)} /> Only people not yet judged</label>
      </div>
      <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <button className="btn" onClick={() => go(true)} disabled={!!busy}>{busy === 'est' ? 'Estimating…' : 'Estimate cost'}</button>
        <button className="btn primary" onClick={() => go(false)} disabled={!!busy}>{busy === 'run' ? 'Judging…' : useAi && aiOk ? 'Run with AI' : 'Run rule-based'}</button>
      </div>
      <ErrorNote e={err} />
      {est && <div className="est">
        {est.persons} persons to judge: {est.rule_based} by rules (free){est.llm_persons ? `, ${est.llm_persons} by AI` : ''}.
        {' '}Estimated AI cost <b>{fmtUsd(est.estimate_usd || 0)}</b>{est.llm_persons ? ` (cap ${fmtUsd(cap)})` : ''}. {est.human_kept ? `${est.human_kept} human judgments will be kept. ` : ''}{est.note}
      </div>}
      {res && <div className="est">
        Judged {res.judged} persons: {res.by_rules} rule-based, {res.by_llm} AI · spent {fmtUsd(res.cost_usd || 0)} · {res.human_kept} human judgments kept. <AiMetaTag meta={res.ai} />
        {res.capped && <> <span className="pill amber">spending cap reached</span> The rest were judged by rules.</>}
        {res.ai?.note && <div className="muted small">{res.ai.note}</div>}
      </div>}
    </div>
  );
}

function RowDetail({ row, thinkerId, schema, demo, onChanged }: { row: TableRow; thinkerId: number; schema: Overview['schema']; demo: boolean; onChanged: () => void }) {
  const [edit, setEdit] = useState(false);
  const [hist, setHist] = useState<HistoryEntry[] | null>(null);
  const j = row.judgment;
  const loadHist = () => j && engagementApi.history(j.id).then(setHist).catch(() => setHist([]));
  return (
    <>
      <div className="why">{j ? j.rationale : 'Not assessed yet.'}</div>
      {j && <div className="muted small">
        Coverage: {j.coverage.located} of {j.coverage.total} citation records located for assessment · {j.method === 'llm' ? `AI (${j.model}) · ${fmtUsd(j.cost_usd)}` : j.method === 'human' ? 'set by a person' : 'rule-based'} · {j.updated_at?.slice(0, 10)}
        {' · '}{row.works_judged} of {row.works_total} cited works judged · <button className="link small" onClick={() => (hist ? setHist(null) : loadHist())}>{hist ? 'Hide history' : 'History'}</button>
      </div>}
      {hist && <div className="hist">{hist.map((h) => <div key={h.id}>{h.at.slice(0, 16).replace('T', ' ')} · {h.actor} · {h.action} · {String((h.before as { depth?: string }).depth ?? '—')} → {String((h.after as { depth?: string }).depth ?? '—')}</div>)}</div>}
      {!demo && !edit && <button className="btn sm" onClick={() => setEdit(true)}>Override depth or relations</button>}
      {!demo && edit && <OverrideForm thinkerId={thinkerId} personId={row.person_id} schema={schema} current={j} onCancel={() => setEdit(false)} onSaved={() => { setEdit(false); onChanged(); }} />}
    </>
  );
}

export default function EngagementTab({ thinkerId, openLedger }: ThinkerTabProps) {
  const demo = useDemo();
  const ov = useLoad(() => engagementApi.overview(thinkerId), [thinkerId]);
  const tb = useLoad(() => engagementApi.table(thinkerId), [thinkerId]);
  const sc = useLoad(() => engagementApi.schemas(), [thinkerId]);
  const [ai, setAi] = useState<AIStatus | null>(null);
  const [showSchemas, setShowSchemas] = useState(false);
  const [filter, setFilter] = useState('');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => { if (!demo) api.aiStatus().then(setAi).catch(() => {}); }, [demo]);
  const reload = () => { ov.reload(); tb.reload(); sc.reload(); };
  const rows = useMemo(() => (tb.data?.rows || []).filter((r) => (!filter || r.depth === filter) && (!q || r.name.toLowerCase().includes(q.toLowerCase()))), [tb.data, filter, q]);
  const schema = tb.data?.schema || ov.data?.schema;

  return (
    <div>
      <ErrorNote e={ov.err || tb.err} />
      <div className="eng-grid">
        {ov.data ? <OverviewCard ov={ov.data} /> : <div className="panel muted">Loading…</div>}
        <div>
          {!demo && <RunPanel thinkerId={thinkerId} ai={ai} onDone={reload} />}
          <div className="panel">
            <h3>Schema</h3>
            <p className="muted small">The depth scale and relation labels this project judges with: <b>{schema?.name}</b>. {demo ? 'The demo uses the built-in schema.' : 'Make your own to use a different scale or vocabulary.'}</p>
            {!demo && <button className="btn sm" onClick={() => setShowSchemas(!showSchemas)}>{showSchemas ? 'Hide schemas' : 'Choose or edit schemas…'}</button>}
            {showSchemas && sc.data && <SchemaEditor schemas={sc.data.schemas} active={sc.data.active} onChange={reload} />}
            {demo && schema && <div className="distlegend" style={{ marginTop: 8 }}>{schema.depths.map((d) => <span key={d.key}><i style={{ background: depthColor(schema, d.key) }} />{d.label}</span>)}</div>}
          </div>
        </div>
      </div>

      <h3 style={{ marginTop: 18 }}>Judgments by person <span className="muted small">· depth of engagement with each person the thinker cites; click a name for the ledger</span></h3>
      {tb.data && tb.data.rows.every((r) => r.depth === 'not_assessed') && <Empty title="Nothing assessed yet">Run the classifier above to judge every cited person and work.</Empty>}
      <div className="jt-filter">
        <label className="inline">Depth <select value={filter} onChange={(e) => setFilter(e.target.value)}><option value="">all</option>{schema?.depths.map((d) => <option key={d.key} value={d.key}>{d.label}</option>)}</select></label>
        <input placeholder="Find a person…" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="muted small">{rows.length} of {tb.data?.total ?? 0} persons · sorted by importance (depth weight × events)</span>
      </div>
      <table className="table jt">
        <thead><tr><th>Person</th><th>Depth of engagement</th><th>How cited</th><th className="num">Events</th><th className="num">Texts</th><th>Summary</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <Fragment key={r.person_id}>
              <tr className={open === r.person_id ? 'open' : ''} onClick={() => setOpen(open === r.person_id ? null : r.person_id)}>
                <td><a href={`#/thinker/${thinkerId}/engagement`} onClick={(e) => { e.preventDefault(); e.stopPropagation(); openLedger(r.person_id); }}>{r.name}</a></td>
                <td><DepthBadge schema={schema} depth={r.depth} label={r.depth_label} method={r.method} status={r.status} model={r.model} /></td>
                <td><RelationTags relations={r.relations} /></td>
                <td className="num">{r.events}</td><td className="num">{r.texts}</td>
                <td className="sum">{r.summary}</td>
              </tr>
              {open === r.person_id && schema && <tr className="detail"><td colSpan={6}><RowDetail row={r} thinkerId={thinkerId} schema={schema} demo={demo} onChanged={reload} /></td></tr>}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}
