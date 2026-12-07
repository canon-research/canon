import { useMemo } from 'react';
import { scaleBand, scaleLinear } from 'd3-scale';
import { ErrorNote } from '../../common';
import { IS_STATIC } from '../../api';
import { useLoad } from '../ui';
import type { ThinkerTabProps } from '../registry';
import { engagementApi } from './api';
import './engagement.css';

const AX = '#8b93a1';

function Bars({ data, years, max, w, h, pad = 0, axis = false, color = '#6ea8fe' }: {
  data: Map<number, number>; years: number[]; max: number; w: number; h: number; pad?: number; axis?: boolean; color?: string;
}) {
  const left = axis ? 34 : pad, bottom = axis ? 22 : pad;
  const x = scaleBand<number>().domain(years).range([left, w - pad]).paddingInner(0.18);
  const y = scaleLinear().domain([0, Math.max(1, max)]).range([h - bottom, pad + (axis ? 6 : 0)]);
  const every = Math.max(1, Math.ceil(years.length / (w / 38)));
  return (
    <svg width="100%" viewBox={`0 0 ${w} ${h}`} role="img">
      {axis && y.ticks(4).filter((t) => Number.isInteger(t)).map((t) => (
        <g key={t}><line x1={left} x2={w - pad} y1={y(t)} y2={y(t)} stroke="#2a2e37" /><text x={left - 6} y={y(t) + 4} textAnchor="end" fontSize={11} fill={AX}>{t}</text></g>
      ))}
      {years.map((yr) => {
        const n = data.get(yr) || 0;
        return n ? <rect key={yr} x={x(yr)} y={y(n)} width={x.bandwidth()} height={h - bottom - y(n)} fill={color} rx={1}><title>{yr}: {n}</title></rect> : null;
      })}
      <line x1={left} x2={w - pad} y1={h - bottom} y2={h - bottom} stroke="#363b47" />
      {axis && years.filter((_, i) => i % every === 0).map((yr) => <text key={yr} x={(x(yr) || 0) + x.bandwidth() / 2} y={h - 6} textAnchor="middle" fontSize={11} fill={AX}>{yr}</text>)}
      {!axis && years.length > 0 && <>
        <text x={left} y={h - 1} fontSize={9.5} fill={AX}>{years[0]}</text>
        <text x={w - pad} y={h - 1} fontSize={9.5} fill={AX} textAnchor="end">{years[years.length - 1]}</text>
      </>}
    </svg>
  );
}

export default function TimelineTab({ thinkerId, filters, openLedger }: ThinkerTabProps) {
  const { data, err } = useLoad(() => engagementApi.timeline(thinkerId, filters), [thinkerId, JSON.stringify(filters)]);
  const years = useMemo(() => {
    if (!data || data.year_from == null || data.year_to == null) return [];
    return Array.from({ length: data.year_to - data.year_from + 1 }, (_, i) => (data.year_from as number) + i);
  }, [data]);
  const byYear = useMemo(() => new Map((data?.years || []).map((y) => [y.year, y.events])), [data]);
  const maxYear = Math.max(1, ...(data?.years || []).map((y) => y.events));
  const staticNote = IS_STATIC && err ? 'The static demo has the timeline for the default filters only. Reset the filters to see it.' : '';

  return (
    <div>
      <ErrorNote e={staticNote ? null : err} />
      {staticNote && <div className="panel muted">{staticNote}</div>}
      {data && (
        <>
          <h3>Citations per year of the citing text</h3>
          <p className="muted small">Each bar counts the citation events (to anyone) in the texts {data.thinker.name} published that year · {data.totals.events.toLocaleString()} events to {data.totals.persons} persons{data.undated ? ` · ${data.undated} events in texts with no year are left out` : ''}. The filters above apply.</p>
          <div className="tl-chart"><Bars data={byYear} years={years} max={maxYear} w={1100} h={210} pad={6} axis /></div>

          <h3 style={{ marginTop: 22 }}>The {data.persons.length} leading persons, year by year</h3>
          <p className="muted small">All small charts share one scale (tallest bar = {data.max_count} event{data.max_count === 1 ? '' : 's'} in one year) over {data.year_from}–{data.year_to}, so heights compare across people. Click a card for the ledger.</p>
          <div className="mult">
            {data.persons.map((p) => (
              <div key={p.id} className="mult-card" onClick={() => openLedger(p.id)} role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && openLedger(p.id)}>
                <div className="nm">{p.name}</div>
                <Bars data={new Map(p.by_year)} years={years} max={data.max_count} w={260} h={64} pad={2} />
                <div className="st"><span>peak {p.peak_year ?? '—'} · {p.peak_count}×</span><span>{p.total} events in {p.texts} text{p.texts === 1 ? '' : 's'}</span></div>
                <div className="st"><span>first–last cited</span><span>{p.first_year === p.last_year ? p.first_year : `${p.first_year}–${p.last_year}`}</span></div>
              </div>
            ))}
          </div>
        </>
      )}
      {!data && !err && <p className="muted">Loading…</p>}
    </div>
  );
}
