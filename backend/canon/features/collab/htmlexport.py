"""A self-contained HTML page for a snapshot: inline JSON plus a small inline renderer (no network, no libraries).

Snapshots with a `persons` list (universe, compare) are drawn as an SVG bubble chart (x: first year cited, y: citation
events, area: texts) with the table underneath; any other arrays of objects are rendered as tables.
"""
from __future__ import annotations

import html
import json

RENDERER = r"""
const D = JSON.parse(document.getElementById('data').textContent);
const NS = 'http://www.w3.org/2000/svg', root = document.getElementById('root');
const el = (t, a = {}, kids = []) => { const e = document.createElement(t); for (const k in a) e.setAttribute(k, a[k]);
  [].concat(kids).forEach(x => e.append(x)); return e; };
const sv = (t, a = {}, txt) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]);
  if (txt != null) e.textContent = txt; return e; };
const cell = v => v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v);
function table(rows, title) {
  const cols = []; rows.forEach(r => Object.keys(r).forEach(k => { if (!cols.includes(k) && typeof r[k] !== 'object') cols.push(k); }));
  root.append(el('h2', {}, title), el('div', {class: 'scroll'}, el('table', {}, [
    el('thead', {}, el('tr', {}, cols.map(c => el('th', {}, c)))),
    el('tbody', {}, rows.map(r => el('tr', {}, cols.map(c => el('td', {}, cell(r[c]))))))])));
}
function bubbles(ps) {
  const W = 900, H = 420, m = {l: 54, r: 20, t: 30, b: 40};
  const xs = ps.map((p, i) => p.first_year ?? i), ys = ps.map(p => p.events || 0), ts = ps.map(p => p.texts || 1);
  const x0 = Math.min(...xs), x1 = Math.max(...xs, x0 + 1), y1 = Math.max(...ys, 1), t1 = Math.max(...ts, 1);
  const X = v => m.l + (v - x0) / (x1 - x0) * (W - m.l - m.r), Y = v => H - m.b - v / y1 * (H - m.t - m.b);
  const s = sv('svg', {viewBox: `0 0 ${W} ${H}`, class: 'chart'});
  s.append(sv('line', {x1: m.l, y1: H - m.b, x2: W - m.r, y2: H - m.b, stroke: '#456'}), sv('line', {x1: m.l, y1: m.t, x2: m.l, y2: H - m.b, stroke: '#456'}));
  s.append(sv('text', {x: W / 2, y: H - 8, fill: '#9ab', 'text-anchor': 'middle'}, 'first year cited'),
           sv('text', {x: 14, y: H / 2, fill: '#9ab', 'text-anchor': 'middle', transform: `rotate(-90 14 ${H / 2})`}, 'citation events'));
  ps.forEach((p, i) => {
    const r = 5 + 20 * Math.sqrt(ts[i] / t1), g = sv('g');
    g.append(sv('title', {}, `${p.name}: ${p.events} events in ${p.texts} texts`),
             sv('circle', {cx: X(xs[i]), cy: Y(ys[i]), r, fill: '#6ea8fe', 'fill-opacity': .45, stroke: '#6ea8fe'}));
    if (i < 14) g.append(sv('text', {x: X(xs[i]) + r + 3, y: Y(ys[i]) + 4, fill: '#dde', 'font-size': 11}, p.name));
    s.append(g);
  });
  root.append(s);
}
const arrays = Object.entries(D.snapshot || {}).filter(([k, v]) => Array.isArray(v) && v.length && typeof v[0] === 'object');
if (D.snapshot && Array.isArray(D.snapshot.persons) && D.snapshot.persons.length) bubbles(D.snapshot.persons);
else if (Array.isArray(D.snapshot) && D.snapshot.length && typeof D.snapshot[0] === 'object') arrays.push(['rows', D.snapshot]);
if (D.snapshot && !Array.isArray(D.snapshot) && typeof D.snapshot === 'object') {
  const flat = Object.entries(D.snapshot).filter(([k, v]) => v == null || typeof v !== 'object');
  if (flat.length) root.append(el('dl', {}, flat.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, cell(v))])));
}
arrays.forEach(([k, v]) => table(v, k));
if (!root.querySelector('svg, table, dl')) root.append(el('pre', {}, JSON.stringify(D.snapshot, null, 2)));
"""

CSS = """body{background:#10141a;color:#dde3ea;font:14px/1.5 system-ui,sans-serif;margin:0;padding:24px 32px;max-width:1000px}
h1{font:600 22px Georgia,serif;margin:0 0 4px}h2{font-size:15px;margin:22px 0 6px;color:#9ab}.meta{color:#8a97a6;font-size:12px}
.chart{width:100%;background:#151b23;border:1px solid #263040;border-radius:6px;margin-top:14px}
.scroll{overflow:auto;max-height:520px}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #263040;padding:4px 8px;text-align:left}th{color:#9ab;position:sticky;top:0;background:#10141a}
dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px}dt{color:#9ab}dd{margin:0}pre{white-space:pre-wrap}
footer{margin-top:28px;color:#6b7785;font-size:12px}"""


def render(title: str, kind: str, snapshot, created_at: str | None = None) -> str:
    data = json.dumps({"title": title, "kind": kind, "snapshot": snapshot, "created_at": created_at},
                      ensure_ascii=False).replace("<", "\\u003c")  # no "</script" or "<!--" in the page; still valid JSON
    return (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
            f"content=\"width=device-width,initial-scale=1\"><title>{html.escape(title)} · Canon Research</title>"
            f"<style>{CSS}</style></head><body><h1>{html.escape(title)}</h1>"
            f"<div class=\"meta\">{html.escape(kind)} snapshot{' · ' + html.escape(created_at[:10]) if created_at else ''}"
            f" · read-only</div><div id=\"root\"></div><footer>Exported from Canon Research. This page is a frozen "
            f"snapshot: it holds its own data and needs no server.</footer>"
            f"<script id=\"data\" type=\"application/json\">{data}</script><script>{RENDERER}</script></body></html>")
