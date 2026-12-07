import { useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import { useAction } from '../ui';
import { Scope, Share, ShareKind, collabApi, downloadHtml } from './api';
import './collab.css';

export const shareUrl = (token: string) => `${window.location.origin}${window.location.pathname}#/s/${token}`;

/** "Share" button for any page: freezes what `getSnapshot()` returns into a link (or a downloadable HTML page). */
export default function ShareButton({ kind, title, getSnapshot, route }: {
  kind: ShareKind; title: string; getSnapshot: () => unknown; route?: string;
}) {
  const demo = useDemo();
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<Scope>('link');
  const [made, setMade] = useState<Share | null>(null);
  const [copied, setCopied] = useState(false);
  const { busy, err, run } = useAction();
  if (demo) return null;
  const create = async () => {
    const s = await run('make', () => collabApi.share({ kind, title, snapshot: getSnapshot(), scope, route: route ?? window.location.hash }));
    if (s) setMade(s);
  };
  const copy = async () => { if (made?.token) { await navigator.clipboard?.writeText(shareUrl(made.token)); setCopied(true); } };
  return (
    <span className="collab-sharewrap">
      <button className="btn sm" onClick={() => { setOpen(!open); setMade(null); setCopied(false); }}>Share</button>
      {open && (
        <div className="collab-pop">
          <b>Share a frozen copy of “{title}”</b>
          <p className="muted" style={{ margin: '4px 0 8px' }}>The link shows what is on screen now, read-only. Later changes do not appear in it.</p>
          {!made ? (<>
            <label>Who can open it
              <select value={scope} onChange={(e) => setScope(e.target.value as Scope)}>
                <option value="link">Anyone with the link</option><option value="public">Public: also listed in the gallery</option><option value="private">Project members only</option>
              </select></label>
            <div style={{ marginTop: 8, display: 'flex', gap: 8 }}>
              <button className="btn sm" disabled={!!busy} onClick={create}>Create link</button>
              <button className="btn sm" onClick={() => run('dl', () => downloadHtml(title, kind, getSnapshot()))}>Download as HTML</button>
            </div></>) : (<>
            <div className="collab-token">{shareUrl(made.token!)}</div>
            <div style={{ marginTop: 8, display: 'flex', gap: 8 }}>
              <button className="btn sm" onClick={copy}>{copied ? 'Copied' : 'Copy link'}</button>
              <a className="btn sm" href={`#/s/${made.token}`}>Open</a><a className="btn sm" href="#/sharing">Manage links</a>
            </div></>)}
          <ErrorNote e={err} />
        </div>
      )}
    </span>
  );
}
