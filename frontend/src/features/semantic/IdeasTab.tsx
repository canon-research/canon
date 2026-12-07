import { useState } from 'react';
import type { ThinkerTabProps } from '../registry';
import type { ReaderTarget } from '../../common';
import { ErrorNote, useDemo } from '../../common';
import { AiMetaTag, Empty, useAction, useLoad } from '../ui';
import { semApi } from './api';
import { ModelNote } from './parts';
import type { Debate, Ideas, Position, Relation, Tension } from './types';
import './semantic.css';

const REL_ORDER = ['defines', 'criticizes', 'builds_on', 'answers'] as const;
const REL_HELP: Record<string, string> = {
  defines: 'Concepts the author coins or defines in their own texts ("I call this…", "by X I mean…", "defined as…").',
  criticizes: 'Views or authors the author argues against ("against X", "X fails to…", "I reject…").',
  builds_on: 'Authors or ideas the author takes forward ("building on X", "following X", "draws on…").',
  answers: 'Objections or authors the author replies to ("in reply to X", "responding to…").',
};
const KIND_LABEL = { shift: 'position shift', contradiction: 'contradiction', qualification: 'qualification' };

export default function IdeasTab({ thinkerId, openReader }: ThinkerTabProps) {
  const demo = useDemo();
  const { data, err, loading, reload } = useLoad<Ideas>(() => semApi.ideas(thinkerId), [thinkerId]);
  const { busy, err: aerr, run } = useAction();
  const [open, setOpen] = useState<string>('criticizes');
  const [showAll, setShowAll] = useState(false);
  if (err) return <ErrorNote e={err} />;
  if (!data) return <p className="muted">{loading ? 'Reading the texts…' : ''}</p>;
  const rel = data.relations;
  return (
    <div>
      <p className="muted small">Read from this thinker's own passages (not their notes or interviewers' questions) by rule-based patterns{demo ? '' : ', optionally checked by AI'}. <ModelNote info={data.model} /></p>
      <ErrorNote e={aerr} />

      <div className="eyebrow">In their own works</div>
      <div className="sem-rel">
        {REL_ORDER.map((k) => (
          <button key={k} className={open === k ? 'on' : ''} onClick={() => setOpen(k)} title={REL_HELP[k]}>
            <div className="sem-count">{rel[k].count}</div>
            <b>{rel[k].label}</b>
            <div className="muted small">{rel[k].count === 1 ? 'passage' : 'passages'}{rel[k].targets ? ` · ${rel[k].targets} ${rel[k].targets === 1 ? 'target' : 'targets'}` : ''}</div>
          </button>
        ))}
      </div>
      <div className="panel">
        <div className="chiprow" style={{ marginTop: 0 }}>
          <h3 style={{ margin: 0 }}>{rel[open as keyof typeof rel].label}</h3>
          <AiMetaTag meta={data.relations_ai} />
          <span className="spacer" />
          {!demo && <button className="btn sm" disabled={!!busy} onClick={() => run('refine', async () => { await semApi.refine(thinkerId); await reload(); })}>{busy === 'refine' ? 'Asking the model…' : 'Check with AI'}</button>}
        </div>
        <p className="muted small">{REL_HELP[open]}</p>
        <RelationList rel={rel[open as keyof typeof rel]} openReader={openReader} />
      </div>

      <div className="eyebrow" style={{ marginTop: 18 }}>Top concepts</div>
      <div className="chiprow">
        {data.concepts.map((c) => (
          <a key={c.slug} className="chip" href={`#/concepts?preset=${c.slug}`} title={`${c.passages} passages in ${c.works} works`}>{c.term}<span className="n">{c.count}</span></a>
        ))}
        {data.concepts.length === 0 && <span className="muted">No recurring terms yet.</span>}
      </div>

      <div className="eyebrow" style={{ marginTop: 18 }}>Debates</div>
      <p className="statsline" style={{ margin: '2px 0 8px' }}>
        {data.summary.debates} debates from {data.summary.positions} positions in {data.summary.works} works · {data.summary.shifts} {data.summary.shifts === 1 ? 'shift' : 'shifts'}
      </p>
      {data.research_changes.available && data.research_changes.items.length > 0 && (
        <div className="sem-callout">
          <h4>What our own research changes</h4>
          <div className="muted small">Your hypotheses compared with the positions this author moved between. Similarity is between your statement and the passage.</div>
          {data.research_changes.items.map((c, i) => (
            <div key={i} className="sem-item"><b>Debate {c.debate}</b> <span className="muted">({c.debate_label})</span> · {c.hypothesis_id ? <a href={`#/hypotheses/${c.hypothesis_id}`}>{c.statement}</a> : c.statement}
              <div>{c.message} <span className="muted">similarity {c.similarity.toFixed(2)}</span></div></div>
          ))}
        </div>
      )}
      {data.debates.length === 0 && <Empty title="No debates found">Debates appear when this author's texts return to a topic from different positions.</Empty>}
      {data.debates.map((d) => <DebateCard key={d.number} d={d} openReader={openReader} />)}

      <div className="eyebrow" style={{ marginTop: 18 }}>Tensions across their texts</div>
      <div className="chiprow" style={{ marginTop: 4 }}>
        <span className="muted small">Pairs of passages from different texts on the same topic with opposing cues (negation, "no longer", "I now think", contrast). Ranked by similarity × cue strength × years apart.</span>
        <span className="spacer" />
        {!demo && <button className="btn sm" disabled={!!busy} onClick={() => run('judge', async () => { await semApi.judge(thinkerId); await reload(); })}>{busy === 'judge' ? 'Asking the model…' : 'Judge top pairs with AI'}</button>}
      </div>
      {data.tensions.length === 0 && <Empty title="No tensions found">Needs at least two texts with passages on the same topic.</Empty>}
      {data.tensions.slice(0, showAll ? 40 : 6).map((t) => <TensionRow key={t.id} t={t} openReader={openReader} />)}
      {data.tensions.length > 6 && <button className="btn sm" onClick={() => setShowAll(!showAll)}>{showAll ? 'Show fewer' : `Show all ${data.tensions.length} tensions`}</button>}
    </div>
  );
}

function RelationList({ rel, openReader }: { rel: Relation; openReader: (t: ReaderTarget) => void }) {
  if (rel.count === 0) return <div className="muted">None found in this thinker's own passages.</div>;
  return (
    <div>
      {rel.by_target.length > 0 && <div className="chiprow">{rel.by_target.map((t) => <span key={t.target} className="tag">{t.target} × {t.n}</span>)}</div>}
      {rel.items.map((it, i) => (
        <div key={i} className="sem-item">
          <div className="chiprow" style={{ margin: 0 }}>
            <b>{it.target || 'unnamed target'}</b>
            <span className="tag" title="The pattern that matched">{it.cue}</span>
            <span className={'pill ' + (it.method === 'llm' ? 'green' : 'amber')} title={it.method === 'llm' ? 'Confirmed by an AI check' : 'Rule-based match, not yet checked'}>{it.method === 'llm' ? 'AI-checked' : 'rule-based'} {it.confidence.toFixed(2)}</span>
          </div>
          <q>{it.sentence}</q>
          <div className="muted small"><a className="link" href="#" onClick={(e) => { e.preventDefault(); openReader({ workId: it.work_id, page: it.page }); }}>{it.work}{it.year ? ` (${it.year})` : ''}, p. {it.printed_page ?? it.page}</a></div>
        </div>
      ))}
    </div>
  );
}

function PosCard({ p, openReader, label }: { p: Position; openReader: (t: ReaderTarget) => void; label: string }) {
  return (
    <div className="pos">
      <div><span className="yr">{p.year ?? 'n.d.'}</span> <span className="muted small">{label}</span></div>
      <q style={{ quotes: 'none' }}>{p.sentence}</q>
      <div className="muted small"><a href="#" onClick={(e) => { e.preventDefault(); openReader({ workId: p.work_id, page: p.page }); }}>{p.work}, p. {p.printed_page ?? p.page}</a></div>
    </div>
  );
}

function DebateCard({ d, openReader }: { d: Debate; openReader: (t: ReaderTarget) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="sem-debate">
      <div className="sem-debate-head">
        <b>Debate {d.number}</b><span>{d.label}</span>
        {d.years.map((y) => <span key={y} className="tag">{y}</span>)}
        <span className="muted small">{d.positions.length} positions · {d.tensions} tensions · {d.shifts} {d.shifts === 1 ? 'shift' : 'shifts'}</span>
        <span className="spacer" />
        <button className="btn sm" onClick={() => setOpen(!open)}>{open ? 'Hide positions' : 'All positions'}</button>
      </div>
      {d.moved && d.from && d.to && (
        <>
          <div className="eyebrow" style={{ marginTop: 8 }}>Where the position moved</div>
          <div className="sem-moved">
            <PosCard p={d.from} openReader={openReader} label="earlier" />
            <span className="arrow">→</span>
            <PosCard p={d.to} openReader={openReader} label="later" />
          </div>
        </>
      )}
      {open && d.positions.map((p) => <PosCard key={p.id} p={p} openReader={openReader} label={p.role === 'early' ? 'earlier side of a tension' : 'later side of a tension'} />)}
    </div>
  );
}

function TensionRow({ t, openReader }: { t: Tension; openReader: (t: ReaderTarget) => void }) {
  const side = (s: Tension['early'], label: string) => (
    <div>
      <div className="small"><b>{s.year ?? 'n.d.'}</b> <span className="muted">{label} · </span>
        <a href="#" onClick={(e) => { e.preventDefault(); openReader({ workId: s.work_id, page: s.page }); }}>{s.work}, p. {s.printed_page ?? s.page}</a></div>
      <div><q>{s.highlight.sentence}</q></div>
    </div>
  );
  return (
    <div className="sem-tension">
      <div className="chiprow" style={{ margin: 0 }}>
        <span className={'pill ' + (t.kind === 'shift' ? 'red' : t.kind === 'contradiction' ? 'amber' : 'green')}>{KIND_LABEL[t.kind]}</span>
        <AiMetaTag meta={t.ai} />
        <span className="muted small" title="similarity × cue strength × years apart">score {t.score.toFixed(2)} · similarity {t.similarity.toFixed(2)} · {t.year_gap} years apart</span>
        {t.cues.slice(0, 4).map((c) => <span key={c} className="tag">{c}</span>)}
      </div>
      <div className="small">{t.explanation}</div>
      <div className="pair">{side(t.early, 'earlier')}{side(t.late, 'later')}</div>
    </div>
  );
}
