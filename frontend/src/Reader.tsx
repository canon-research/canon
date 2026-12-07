import { useEffect, useState } from 'react';
import { api } from './api';
import type { PageData, WorkDetail } from './types';
import { ErrorNote, ReaderTarget } from './common';

export default function Reader({ target, onClose, onPage }: { target: ReaderTarget; onClose: () => void; onPage: (p: number) => void }) {
  const [work, setWork] = useState<WorkDetail | null>(null);
  const [page, setPage] = useState<PageData | null>(null);
  const [err, setErr] = useState<unknown>(null);

  useEffect(() => { api.work(target.workId).then(setWork).catch(setErr); }, [target.workId]);
  useEffect(() => { setErr(null); api.page(target.workId, target.page).then(setPage).catch(setErr); }, [target.workId, target.page]);
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); onClose(); }
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === 'ArrowRight' && work && target.page < work.pages) onPage(target.page + 1);
      if (e.key === 'ArrowLeft' && target.page > 1) onPage(target.page - 1);
    };
    window.addEventListener('keydown', f, true);
    return () => window.removeEventListener('keydown', f, true);
  });

  return (
    <div className="reader-wrap" onClick={onClose}>
      <aside className="reader" onClick={(e) => e.stopPropagation()}>
        <div className="reader-head">
          <div>
            <div className="eyebrow">Reader</div>
            <div className="reader-title">{work?.title || '…'} {work?.year && <span className="muted">{work.year}</span>}</div>
            {work && <div className="muted">{work.thinker} · {work.kind} · {work.filename}</div>}
          </div>
          <button className="x" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="reader-nav">
          <button className="btn sm" disabled={target.page <= 1} onClick={() => onPage(target.page - 1)}>← Prev</button>
          <span>Page <input type="number" min={1} max={work?.pages} value={target.page} onChange={(e) => { const n = Number(e.target.value); if (n >= 1 && (!work || n <= work.pages)) onPage(n); }} /> of {work?.pages ?? '…'}
            {page?.printed_page && <span className="muted"> · printed p. {page.printed_page}</span>}</span>
          <button className="btn sm" disabled={!!work && target.page >= work.pages} onClick={() => onPage(target.page + 1)}>Next →</button>
        </div>
        <ErrorNote e={err} />
        <pre className="reader-text">{page?.text ?? ''}</pre>
      </aside>
    </div>
  );
}
