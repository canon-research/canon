import { useEffect, useState } from 'react';
import { api } from '../../api';
import { ErrorNote, ReaderTarget, useDemo } from '../../common';
import { AiMetaTag, useLoad } from '../ui';
import { engagementApi } from './api';
import { DepthBadge, RelationTags } from './depth';
import OverrideForm from './OverrideForm';
import type { Explain, Judgment, Passage, Schema, WorkBlock } from './types';

let aiAvail: Promise<boolean> | null = null;
/** True when an AI provider is configured (never in the demo), so "explain" can use it. */
function useAiAvailable(): boolean {
  const demo = useDemo();
  const [ok, setOk] = useState(false);
  useEffect(() => {
    if (demo) return;
    aiAvail = aiAvail || api.aiStatus().then((s) => s.available).catch(() => false);
    aiAvail.then(setOk);
  }, [demo]);
  return ok;
}

export function PassageLinks({ p, openReader }: { p: Passage; openReader: (t: ReaderTarget) => void }) {
  const printed = p.printed_page && String(p.printed_page) !== String(p.page) ? p.printed_page : null;
  return (
    <div className="pass">
      <blockquote>{p.snippet || p.note_text}</blockquote>
      <div className="pg">
        {p.work_title}{p.year ? ` (${p.year})` : ''} · <button className="link" onClick={() => openReader({ workId: p.work_id, page: p.page })} title="Open the PDF page in the reader">PDF p. {p.page} ↗</button>
        {printed ? ` · printed p. ${printed}` : ''} · {p.location.replace('_', ' ')}
      </div>
    </div>
  );
}

function Coverage({ j }: { j: Judgment }) {
  return <div className="cov">{j.coverage.located} of {j.coverage.total} citation records located for assessment · {j.method === 'llm' ? `AI ${j.model}` : j.method === 'human' ? 'your judgment' : 'rule-based'}</div>;
}

function WorkCard({ w, schema, thinkerId, personId, openReader, extra, demo, onChanged }: {
  w: WorkBlock; schema: Schema; thinkerId: number; personId: number; openReader: (t: ReaderTarget) => void;
  extra?: React.ReactNode; demo: boolean; onChanged: () => void;
}) {
  const [edit, setEdit] = useState(false);
  const j = w.judgment;
  return (
    <div className="cw">
      <div>
        <DepthBadge schema={schema} depth={w.depth} label={w.depth_label} method={j?.method} status={j?.status} model={j?.model} />
        {' '}<span className="muted">{w.events} events · {w.texts} text{w.texts === 1 ? '' : 's'}</span>
      </div>
      <div className="cw-title">{w.title} {w.year && <span className="muted">{w.year}</span>}</div>
      {j && <RelationTags relations={j.relations.map((r) => ({ name: r.name, count: r.event_ids.length || undefined }))} />}
      {j?.rationale && <div className="rationale">{j.rationale}</div>}
      {j && <Coverage j={j} />}
      {w.passages.length > 0 && (
        <details>
          <summary>Why this rank · {w.passages.length} passage{w.passages.length === 1 ? '' : 's'}</summary>
          {w.passages.map((p) => <PassageLinks key={p.event_id} p={p} openReader={openReader} />)}
        </details>
      )}
      {!demo && !edit && <button className="link small" onClick={() => setEdit(true)}>Adjust depth or relations</button>}
      {!demo && edit && <OverrideForm thinkerId={thinkerId} personId={personId} citedWorkId={w.cited_work_id} schema={schema} current={j} onCancel={() => setEdit(false)} onSaved={() => { setEdit(false); onChanged(); }} />}
      {extra}
    </div>
  );
}

export function CitedBackLine({ thinkerId, personId, openReader }: { thinkerId: number; personId: number; openReader: (t: ReaderTarget) => void }) {
  const { data } = useLoad(() => engagementApi.citedBack(thinkerId, personId), [thinkerId, personId]);
  const [show, setShow] = useState(false);
  if (!data) return null;
  return (
    <div className="cback">
      <b>Cited back?</b> {data.cited_back === null ? <span className="muted">{data.text}</span> : <span>{data.text}</span>}
      {data.examples.length > 0 && <> <button className="link small" onClick={() => setShow(!show)}>{show ? 'hide' : 'show passages'}</button></>}
      {show && data.examples.map((e) => <PassageLinks key={e.event_id} openReader={openReader}
        p={{ ...e, location: 'in text', form: '', note_text: null }} />)}
    </div>
  );
}

/** Engagement part of the ledger drawer: how deeply this thinker engages the person, then cited works by importance. */
export function EngagementBlock({ thinkerId, personId, ledgerWorks, unattributed, openReader, extra, version = 0 }: {
  thinkerId: number; personId: number; ledgerWorks: { id: number; title: string; year: number | null; events: number; texts: number }[];
  unattributed: number; openReader: (t: ReaderTarget) => void; extra?: (w: { id: number; title: string; year: number | null }) => React.ReactNode; version?: number;
}) {
  const demo = useDemo();
  const [n, setN] = useState(0);
  const { data, err, reload } = useLoad(() => engagementApi.person(thinkerId, personId), [thinkerId, personId, version, n]);
  const [edit, setEdit] = useState(false);
  const changed = () => { setN((x) => x + 1); reload(); };
  const shown = new Map(ledgerWorks.map((w) => [w.id, w]));
  const pj = data?.person_judgment.judgment;
  return (
    <>
      <section>
        <h4>Engagement with this person</h4>
        <ErrorNote e={err} />
        {data && (
          <div className="eng-person">
            <DepthBadge schema={data.schema} depth={data.depth} label={data.depth_label} method={pj?.method} status={pj?.status} model={pj?.model} />
            {pj && <> <RelationTags relations={pj.relations.map((r) => ({ name: r.name, count: r.event_ids.length || undefined }))} /></>}
            {pj?.summary && <p><b>{pj.summary}</b></p>}
            {pj?.rationale && <p className="small">{pj.rationale}</p>}
            {!pj && <p className="muted small">Not assessed yet. Run the classifier on the Engagement tab.</p>}
            {pj && <Coverage j={pj} />}
            {data.person_judgment.passages.length > 0 && (
              <details className="cw"><summary>Why this rank · {data.person_judgment.passages.length} passages</summary>
                {data.person_judgment.passages.map((p) => <PassageLinks key={p.event_id} p={p} openReader={openReader} />)}
              </details>
            )}
            {!demo && !edit && <button className="link small" onClick={() => setEdit(true)}>Override depth or relations</button>}
            {!demo && edit && <OverrideForm thinkerId={thinkerId} personId={personId} schema={data.schema} current={pj ?? null} onCancel={() => setEdit(false)} onSaved={() => { setEdit(false); changed(); }} />}
          </div>
        )}
        <CitedBackLine thinkerId={thinkerId} personId={personId} openReader={openReader} />
      </section>
      <section>
        <h4>Cited works by importance</h4>
        {data ? (
          <>
            <p className="muted small">{data.works.length} cited work{data.works.length === 1 ? '' : 's'} · ranked by depth weight × events · {data.works.filter((w) => w.depth !== 'not_assessed').length} assessed</p>
            {data.works.map((w) => {
              const lw = shown.get(w.cited_work_id);
              return <WorkCard key={w.cited_work_id} w={lw ? { ...w, events: lw.events, texts: lw.texts } : w} schema={data.schema} thinkerId={thinkerId} personId={personId}
                openReader={openReader} demo={demo} onChanged={changed} extra={extra?.({ id: w.cited_work_id, title: w.title, year: w.year })} />;
            })}
            <p className="muted small">{unattributed} events not tied to a specific cited work</p>
          </>
        ) : (
          <>
            <p className="muted small">{ledgerWorks.length} cited works</p>
            {ledgerWorks.map((w) => (
              <div key={w.id} className="cw"><span className="badge">Not assessed</span> <span className="muted">{w.events} events · {w.texts} texts</span>
                <div className="cw-title">{w.title} {w.year && <span className="muted">{w.year}</span>}</div>{extra?.(w)}</div>
            ))}
          </>
        )}
      </section>
    </>
  );
}

export function ExplainCitation({ eventId }: { eventId: number }) {
  const demo = useDemo();
  const ai = useAiAvailable();
  const [out, setOut] = useState<Explain | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (out) { setOut(null); return; }
    setBusy(true); setErr(null);
    try { setOut(await engagementApi.explain(eventId, ai && !demo)); } catch (e) { setErr(e); }
    setBusy(false);
  };
  return (
    <>
      <button className="link small" onClick={go} disabled={busy}>{busy ? 'explaining…' : out ? 'hide explanation' : 'explain this citation'}</button>
      <ErrorNote e={err} />
      {out && <div className="explain">{out.paragraph} <AiMetaTag meta={out.ai} /></div>}
    </>
  );
}
