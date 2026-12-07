// A small, safe Markdown renderer for memos: no HTML is ever interpreted, links must be http(s), and citation tokens
// such as [@w12, p. 43] / [@c5] show as author-date citations (hover for the full reference).
import type { ReactNode } from 'react';
import type { RefInfo } from './api';

const INLINE_SRC = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(\[[^\]]+\]\(https?:\/\/[^)\s]+\))|(\[@([wc])(\d+)(?:,\s*p{1,2}\.?\s*([^\]]+?))?\])/g;

export function inline(s: string, refs: Record<string, RefInfo> = {}, key = ''): ReactNode[] {
  const out: ReactNode[] = [];
  let pos = 0;
  let m: RegExpExecArray | null;
  const INLINE = new RegExp(INLINE_SRC.source, 'g'); // one per call: inline() recurses, and a shared lastIndex would loop forever
  while ((m = INLINE.exec(s))) {
    if (m.index > pos) out.push(s.slice(pos, m.index));
    const k = `${key}${m.index}`;
    if (m[1]) out.push(<code key={k}>{m[1].slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={k}>{inline(m[2].slice(2, -2), refs, k)}</strong>);
    else if (m[3]) out.push(<em key={k}>{inline(m[3].slice(1, -1), refs, k)}</em>);
    else if (m[4]) {
      const mm = /^\[([^\]]+)\]\((.+)\)$/.exec(m[4])!;
      out.push(<a key={k} href={mm[2]} target="_blank" rel="noreferrer noopener">{mm[1]}</a>);
    } else {
      const ref = refs[`${m[6]}${m[7]}`];
      const page = m[8] ? `, p. ${m[8].trim()}` : '';
      out.push(<span key={k} className="mm-cite" title={ref ? ref.entry : 'Source not found'}>{ref ? `(${ref.label}${page})` : '(source unavailable)'}</span>);
    }
    pos = m.index + m[0].length;
  }
  if (pos < s.length) out.push(s.slice(pos));
  return out;
}

interface Item { indent: number; ordered: boolean; text: string }
const LI = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;

function list(items: Item[], refs: Record<string, RefInfo>, key: string): ReactNode {
  let pos = 0;
  const parse = (indent: number): ReactNode => {
    const ordered = items[pos].ordered;
    const lis: ReactNode[] = [];
    while (pos < items.length && items[pos].indent === indent) {
      const it = items[pos++];
      const kids = pos < items.length && items[pos].indent > indent ? parse(items[pos].indent) : null;
      lis.push(<li key={lis.length}>{inline(it.text, refs, `${key}${pos}`)}{kids}</li>);
    }
    return ordered ? <ol key={`${key}o${pos}`}>{lis}</ol> : <ul key={`${key}u${pos}`}>{lis}</ul>;
  };
  const nodes: ReactNode[] = [];
  while (pos < items.length) nodes.push(parse(items[pos].indent));
  return nodes;
}

export function Markdown({ text, refs = {} }: { text: string; refs?: Record<string, RefInfo> }) {
  const lines = text.replace(/\r/g, '').split('\n');
  const out: ReactNode[] = [];
  let i = 0;
  const startsBlock = (l: string) => /^(#{1,4}\s|```|>|\s*([-*+]|\d+[.)])\s|\s*([-*_])\3{2,}\s*$)/.test(l);
  while (i < lines.length) {
    const line = lines[i];
    const key = `b${i}`;
    if (!line.trim()) { i++; continue; }
    if (line.trim().startsWith('```')) {
      const buf: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith('```')) buf.push(lines[i++]);
      i++;
      out.push(<pre key={key}><code>{buf.join('\n')}</code></pre>);
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      const L = h[1].length;
      const Tag = (`h${Math.min(L + 1, 5)}`) as 'h2' | 'h3' | 'h4' | 'h5';
      out.push(<Tag key={key}>{inline(h[2], refs, key)}</Tag>);
      i++;
      continue;
    }
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { out.push(<hr key={key} />); i++; continue; }
    if (line.startsWith('>')) {
      const buf: string[] = [];
      while (i < lines.length && lines[i].startsWith('>')) buf.push(lines[i++].replace(/^>\s?/, ''));
      out.push(<blockquote key={key}>{inline(buf.join(' '), refs, key)}</blockquote>);
      continue;
    }
    if (LI.test(line)) {
      const items: Item[] = [];
      while (i < lines.length && LI.test(lines[i])) {
        const m = LI.exec(lines[i])!;
        items.push({ indent: m[1].replace(/\t/g, '    ').length, ordered: /\d/.test(m[2]), text: m[3] });
        i++;
      }
      out.push(<div key={key}>{list(items, refs, key)}</div>);
      continue;
    }
    const buf: string[] = [];
    while (i < lines.length && lines[i].trim() && !(buf.length && startsBlock(lines[i]))) buf.push(lines[i++]);
    out.push(<p key={key}>{inline(buf.join(' '), refs, key)}</p>);
  }
  return <div className="mm-md">{out}</div>;
}
