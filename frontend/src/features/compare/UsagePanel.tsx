import { ErrorNote, ReaderTarget } from '../../common';
import type { Filters } from '../../types';
import { useLoad } from '../ui';
import { compareApi } from './api';
import type { Context, Usage } from './types';

function Ctx({ c, tag, openReader }: { c: Context; tag?: string; openReader: (t: ReaderTarget) => void }) {
  const printed = c.printed_page && String(c.printed_page) !== String(c.page) ? ` · printed p. ${c.printed_page}` : '';
  return (
    <div className={'ctx' + (tag ? ' ' + tag.split(' ')[0] : '')}>
      {tag && <span className="tag">{tag}</span>}
      <blockquote>{c.snippet}</blockquote>
      <div className="muted small">{c.work_title}{c.year ? ` (${c.year})` : ''} · <button className="link" onClick={() => openReader({ workId: c.work_id, page: c.page })}>PDF p. {c.page} ↗</button>{printed} · {c.location.replace('_', ' ')}</div>
    </div>
  );
}

function Pairs({ u, names, openReader }: { u: Usage; names: Record<number, string>; openReader: (t: ReaderTarget) => void }) {
  const byEv = new Map(u.thinkers.flatMap((t) => t.contexts.map((c) => [c.event_id, c] as const)));
  return (
    <>
      {u.pairs.map((p) => (
        <div key={`${p.a}-${p.b}`} className="pairbox">
          <div className="sim">
            <b>{names[p.a]} and {names[p.b]}</b> use {u.person.name.split(',')[0]} {p.score == null ? 'in no comparable contexts' : <>with usage similarity <b>{p.score.toFixed(2)}</b> <span className={'pill ' + (p.label === 'very similar' ? 'green' : p.label === 'related' ? 'amber' : 'red')}>{p.label}</span></>}
            <span className="meter"><i style={{ width: `${Math.max(0, Math.min(1, p.score ?? 0)) * 100}%` }} /></span>
          </div>
          {[['Most similar contexts', p.most], ['Least similar contexts', p.least]].map(([title, list]) => (
            <div key={title as string}>
              <div className="eyebrow" style={{ marginTop: 10 }}>{title as string}</div>
              {(list as Usage['pairs'][0]['most']).slice(0, 2).map((m) => (
                <div className="pair" key={m.a_event + '-' + m.b_event}>
                  {byEv.get(m.a_event) && <Ctx c={byEv.get(m.a_event)!} openReader={openReader} />}
                  {byEv.get(m.b_event) && <Ctx c={byEv.get(m.b_event)!} openReader={openReader} />}
                  <span className="muted small simscore">similarity {m.score.toFixed(2)}</span>
                </div>
              ))}
            </div>
          ))}
        </div>
      ))}
    </>
  );
}

/** One shared person, as each thinker uses them: contexts side by side plus how alike the usage is. */
export default function UsagePanel({ ids, personId, filters, names, openReader, onClose }: {
  ids: number[]; personId: number; filters: Filters; names: Record<number, string>; openReader: (t: ReaderTarget) => void; onClose: () => void;
}) {
  const { data, err } = useLoad(() => compareApi.usage(ids, personId, filters), [ids.join(','), personId, JSON.stringify(filters)]);
  return (
    <div className="panel usage" id="usage">
      <div className="mhead"><h3>{data ? `How each thinker uses ${data.person.name}` : 'Loading contexts…'}</h3><button className="x" onClick={onClose} aria-label="Close">✕</button></div>
      <ErrorNote e={err} />
      {data && (
        <>
          <p className="muted small">{data.embedding.note} Model: {data.embedding.model}.</p>
          <Pairs u={data} names={names} openReader={openReader} />
          <h4 style={{ marginTop: 16 }}>All contexts, side by side</h4>
          <div className="cols" style={{ gridTemplateColumns: `repeat(${data.thinkers.length}, minmax(0, 1fr))` }}>
            {data.thinkers.map((t) => (
              <div key={t.thinker_id}>
                <div className="eyebrow">{names[t.thinker_id]} · {t.events} events in {t.texts} text{t.texts === 1 ? '' : 's'}</div>
                {t.contexts.map((c) => <Ctx key={c.event_id} c={c} openReader={openReader} />)}
                {t.events > t.contexts.length && <p className="muted small">{t.events - t.contexts.length} more not shown</p>}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
