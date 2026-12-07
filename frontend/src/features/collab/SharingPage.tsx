import { useState } from 'react';
import { ErrorNote, useDemo } from '../../common';
import type { PageProps } from '../registry';
import { useProject } from '../project';
import { useAction, useLoad } from '../ui';
import { Invite, Role, Scope, Share, collabApi, setToken, getToken } from './api';
import { shareUrl } from './ShareButton';
import SignedInAs from './SignedInAs';
import './collab.css';

const when = (s: string | null) => (s ? new Date(s).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : 'never');
const ROLE_HELP: Record<Role, string> = { viewer: 'can read', editor: 'can read and change', owner: 'can also manage members, sharing and sync' };
const copyText = (t: string) => navigator.clipboard?.writeText(t);

function Mode({ reload }: { reload: () => void }) {
  const demo = useDemo();
  const { data: st, reload: reloadSt } = useLoad(() => collabApi.status(), []);
  const { data: me, reload: reloadMe } = useLoad(() => collabApi.me(), []);
  const { busy, err, run } = useAction();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [issued, setIssued] = useState<string | null>(null);
  const [tok, setTok] = useState('');
  const [copied, setCopied] = useState(false);
  const refresh = () => { reloadSt(); reloadMe(); reload(); };
  if (!st) return <ErrorNote e={err} />;
  const enable = async (e: React.FormEvent) => {
    e.preventDefault();
    const r = await run('boot', () => collabApi.bootstrap(name, email));
    if (r) { setIssued(r.token); }
  };
  const signIn = (t: string) => { setToken(t.trim() || null); window.location.reload(); };
  return (
    <div className="panel">
      <h3>Mode: {st.mode === 'multi' ? 'multi-user' : 'single-user, local'}</h3>
      <ErrorNote e={err} />
      {issued ? (<>
        <p><b>Multi-user mode is on.</b> You are the administrator and the owner of every project. This is your access token. It is shown once: copy it now.</p>
        <div className="collab-token">{issued}</div>
        <p style={{ display: 'flex', gap: 8 }}>
          <button className="btn sm" onClick={() => { copyText(issued); setCopied(true); }}>{copied ? 'Copied' : 'Copy token'}</button>
          <button className="btn sm" onClick={() => signIn(issued)}>Use this token in this browser</button></p>
      </>) : st.mode === 'single' ? (<>
        <p className="muted">Canon is a local tool for one person: no accounts, no sign-in, and nothing leaves this machine. Turn on multi-user mode only if other people will connect to this Canon over a network. Every request then needs an access token, and each project has owners, editors and viewers.</p>
        {demo ? <p className="muted">The read-only demo cannot switch modes.</p> : st.can_bootstrap ? (
          <form onSubmit={enable} className="row" style={{ alignItems: 'flex-end', gap: 8 }}>
            <label>Your name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
            <label>Email (optional)<input value={email} onChange={(e) => setEmail(e.target.value)} /></label>
            <button className="btn" disabled={!!busy}>Enable multi-user mode</button>
          </form>
        ) : <p className="muted">The first user can only be created from the machine Canon runs on (open it at http://localhost). Or set CANON_AUTH=1 and restart.</p>}
      </>) : (<>
        <p><SignedInAs /></p>
        {me && !me.signed_in && (
          <div className="row" style={{ gap: 8, alignItems: 'flex-end' }}>
            <label>Access token<input value={tok} onChange={(e) => setTok(e.target.value)} placeholder="cnu_…" /></label>
            <button className="btn" disabled={!tok.trim()} onClick={() => signIn(tok)}>Sign in</button>
            <span className="muted">Have an invitation instead? <a className="link" href="#/join">Join with it</a>.</span>
          </div>)}
        {me?.signed_in && <p style={{ display: 'flex', gap: 8 }}>
          <button className="btn sm" onClick={async () => { if (!window.confirm('Replace your access token? The old one stops working.')) return; const r = await run('rot', () => collabApi.rotateToken()); if (r) { setToken(r.token); setIssued(r.token); } }}>New access token</button>
          <button className="btn sm" onClick={() => { setToken(null); window.location.reload(); }}>Sign out of this browser</button>
          {me.user?.is_admin && !st.forced_by_env && <button className="btn sm" onClick={async () => { if (window.confirm('Switch back to single-user mode? Accounts are kept but no longer asked for.')) { await run('off', () => collabApi.disable()); setToken(null); window.location.reload(); } }}>Switch to single-user mode</button>}
        </p>}
        {st.forced_by_env && <p className="muted">Multi-user mode is set by CANON_AUTH in the environment.</p>}
      </>)}
      {getToken() && st.mode === 'single' && <p className="muted">This browser still holds an access token from an earlier session. <button className="link" onClick={() => { setToken(null); refresh(); }}>Forget it</button></p>}
    </div>
  );
}

function Members() {
  const { project } = useProject();
  const { data: me } = useLoad(() => collabApi.me(), []);
  const { data: members, err, reload } = useLoad(() => collabApi.members(), []);
  const { data: invites, reload: reloadInv } = useLoad(() => collabApi.invites().catch(() => [] as Invite[]), []);
  const { busy, err: aerr, run } = useAction();
  const [role, setRole] = useState<Role>('viewer');
  const [note, setNote] = useState('');
  const [fresh, setFresh] = useState<Invite | null>(null);
  const owner = me?.role === 'owner';
  const act = (fn: () => Promise<unknown>) => run('x', fn).then(() => { reload(); reloadInv(); });
  const link = fresh?.link ? `${window.location.origin}${window.location.pathname}${fresh.link}` : '';
  return (
    <div className="panel">
      <h3>Members of {project?.name || 'this project'} <span className="muted">({members?.length || 0} people)</span></h3>
      <ErrorNote e={err || aerr} />
      <table className="table">
        <thead><tr><th>Name</th><th>Role</th><th>Last seen</th><th /></tr></thead>
        <tbody>{(members || []).map((m) => (
          <tr key={m.user_id}>
            <td>{m.name}{m.is_admin && <span className="tag" style={{ marginLeft: 6 }}>admin</span>}<div className="muted">{m.email}</div></td>
            <td>{owner ? <select value={m.role} onChange={(e) => act(() => collabApi.setRole(m.user_id, e.target.value as Role))}>
              {(['viewer', 'editor', 'owner'] as Role[]).map((r) => <option key={r} value={r}>{r}</option>)}</select> : m.role}</td>
            <td className="muted">{when(m.last_seen)}</td>
            <td>{owner && <button className="btn sm" onClick={() => { if (window.confirm(`Remove ${m.name} from this project?`)) act(() => collabApi.removeMember(m.user_id)); }}>Remove</button>}</td>
          </tr>))}</tbody>
      </table>
      {owner && (<>
        <h4>Invite someone</h4>
        <div className="row" style={{ gap: 8, alignItems: 'flex-end' }}>
          <label>Role<select value={role} onChange={(e) => setRole(e.target.value as Role)}>{(['viewer', 'editor', 'owner'] as Role[]).map((r) => <option key={r} value={r}>{r} ({ROLE_HELP[r]})</option>)}</select></label>
          <label>Note (for you)<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <button className="btn" disabled={!!busy} onClick={async () => { const i = await run('inv', () => collabApi.invite(role, note)); if (i) { setFresh(i); setNote(''); reloadInv(); } }}>Create invitation</button>
        </div>
        {fresh && <div style={{ marginTop: 8 }}><div className="muted">Send this link to the person. It works once and is shown only now.</div>
          <div className="collab-token">{link}</div>
          <button className="btn sm" style={{ marginTop: 6 }} onClick={() => copyText(link)}>Copy invitation link</button></div>}
        {(invites || []).length > 0 && <table className="table" style={{ marginTop: 10 }}>
          <thead><tr><th>Invitation</th><th>Status</th><th>Expires</th><th /></tr></thead>
          <tbody>{(invites || []).map((i) => <tr key={i.id}><td>{i.role}{i.note && ` · ${i.note}`}</td><td>{i.state}{i.used_by ? ` by ${i.used_by}` : ''}</td><td className="muted">{when(i.expires_at)}</td>
            <td>{i.state === 'open' && <button className="btn sm" onClick={() => act(() => collabApi.revokeInvite(i.id))}>Revoke</button>}</td></tr>)}</tbody></table>}
      </>)}
    </div>
  );
}

function Shares() {
  const demo = useDemo();
  const { data: me } = useLoad(() => collabApi.me(), []);
  const { data, err, reload } = useLoad(() => collabApi.shares(), []);
  const { busy, err: aerr, run } = useAction();
  const [copied, setCopied] = useState<number | null>(null);
  const can = !demo && me?.role === 'owner';
  const act = (fn: () => Promise<unknown>) => run('x', fn).then(reload);
  const row = (s: Share) => (
    <tr key={s.id} style={s.state !== 'active' ? { opacity: 0.55 } : undefined}>
      <td><b>{s.title}</b><div className="muted">{s.kind} · by {s.created_by} · {when(s.created_at)}</div></td>
      <td>{can && s.state === 'active' ? <select value={s.scope} onChange={(e) => act(() => collabApi.patchShare(s.id, { scope: e.target.value as Scope }))}>
        <option value="private">members only</option><option value="link">anyone with link</option><option value="public">public gallery</option></select> : s.scope}</td>
      <td>{s.state}<div className="muted">{s.views} opens</div></td>
      <td style={{ whiteSpace: 'nowrap' }}>
        {s.token && s.state === 'active' && <>
          <button className="btn sm" onClick={() => { copyText(shareUrl(s.token!)); setCopied(s.id); }}>{copied === s.id ? 'Copied' : 'Copy link'}</button>{' '}
          <a className="btn sm" href={`#/s/${s.token}`}>Open</a>{' '}</>}
        {can && (s.state === 'active' ? <button className="btn sm" onClick={() => act(() => collabApi.patchShare(s.id, { revoked: true }))}>Revoke</button>
          : <button className="btn sm" onClick={() => { if (window.confirm('Delete this link record?')) act(() => collabApi.deleteShare(s.id)); }}>Delete</button>)}
      </td>
    </tr>
  );
  return (
    <div className="panel">
      <h3>Share links <span className="muted">({data?.filter((s) => s.state === 'active').length || 0} active)</span></h3>
      <p className="muted">A share link is a frozen, read-only copy of a chart or table, made with the Share button on a page. It reveals only what was on screen when it was made. “Public gallery” links are also listed for anyone who can reach this Canon.</p>
      <ErrorNote e={err || aerr} />
      {data && data.length === 0 ? <div className="muted">Nothing shared yet. Use the Share button on a page.</div> :
        <table className="table"><thead><tr><th>What</th><th>Who can open it</th><th>Status</th><th /></tr></thead><tbody>{(data || []).map(row)}</tbody></table>}
      {busy && <span className="muted">Working…</span>}
    </div>
  );
}

function Sync() {
  const demo = useDemo();
  const { project, refresh } = useProject();
  const { data: me } = useLoad(() => collabApi.me(), []);
  const { data, err, reload } = useLoad(() => collabApi.remotes().catch(() => []), []);
  const { busy, err: aerr, run } = useAction();
  const [f, setF] = useState({ name: '', base_url: '', token: '', corpus: true });
  const [folder, setFolder] = useState('');
  const [msg, setMsg] = useState('');
  if (demo || (me && me.role !== 'owner')) return null;
  const act = (label: string, fn: () => Promise<unknown>, after?: (r: any) => string) => run(label, fn).then((r) => { if (r !== undefined && after) setMsg(after(r)); reload(); });
  return (
    <div className="panel">
      <h3>Sync <span className="muted">(optional)</span></h3>
      <p className="muted">Canon works fully on its own. To keep a copy of <b>{project?.name}</b> on another Canon server, or in a folder that Dropbox or Syncthing already syncs, use the options below. A sync copies the whole project (and, if ticked, the held texts): the receiving side's version of the same project is replaced, so the last sync wins.</p>
      <ErrorNote e={err || aerr} />
      {msg && <div className="note">{msg}</div>}
      <h4>Other Canon servers</h4>
      {(data || []).length > 0 && <table className="table"><thead><tr><th>Server</th><th>Last push</th><th>Last pull</th><th>Status</th><th /></tr></thead>
        <tbody>{(data || []).map((r) => (
          <tr key={r.id}><td><b>{r.name}</b><div className="muted">{r.base_url}{r.token_set ? ' · token set' : ''}{r.corpus ? '' : ' · project data only'}</div></td>
            <td className="muted">{when(r.last_pushed_at)}</td><td className="muted">{when(r.last_pulled_at)}</td>
            <td>{r.status === 'error' ? <span className="red-t" title={r.last_error}>error: {r.last_error}</span> : r.status}</td>
            <td style={{ whiteSpace: 'nowrap' }}>
              <button className="btn sm" disabled={!!busy} onClick={() => act('push', () => collabApi.push(r.id), () => `Pushed to ${r.name}.`)}>Push</button>{' '}
              <button className="btn sm" disabled={!!busy} onClick={() => { if (window.confirm(`Replace this project's data with ${r.name}'s copy?`)) act('pull', () => collabApi.pull(r.id), () => `Pulled from ${r.name}.`).then(refresh); }}>Pull</button>{' '}
              <button className="btn sm" onClick={() => act('del', () => collabApi.deleteRemote(r.id))}>Remove</button></td></tr>))}</tbody></table>}
      <form className="row" style={{ gap: 8, alignItems: 'flex-end', marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); act('add', () => collabApi.addRemote(f)).then(() => setF({ ...f, name: '', base_url: '', token: '' })); }}>
        <label>Name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label>Address<input value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })} placeholder="https://canon.example.org" required /></label>
        <label>Access token (if it needs one)<input value={f.token} onChange={(e) => setF({ ...f, token: e.target.value })} type="password" /></label>
        <label style={{ whiteSpace: 'nowrap' }}><input type="checkbox" checked={f.corpus} onChange={(e) => setF({ ...f, corpus: e.target.checked })} /> send held texts</label>
        <button className="btn" disabled={!!busy}>Add server</button>
      </form>
      <h4>A folder on this machine</h4>
      <div className="row" style={{ gap: 8, alignItems: 'flex-end' }}>
        <label style={{ flex: 1 }}>Folder path<input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="~/Dropbox/canon" /></label>
        <button className="btn" disabled={!!busy || !folder} onClick={() => act('fx', () => collabApi.folderExport(folder), (r) => `Wrote ${r.file} (${Math.round(r.bytes / 1024)} KB).`)}>Export this project</button>
        <button className="btn" disabled={!!busy || !folder} onClick={() => act('fi', () => collabApi.folderImport(folder), (r) => r.results.map((x: any) => `${x.file}: ${x.error || (x.created ? 'imported as a new project' : 'replaced the matching project')}`).join(' · ')).then(refresh)}>Import from folder</button>
      </div>
    </div>
  );
}

function Activity() {
  const { data } = useLoad(() => collabApi.activity(), []);
  if (!data || !data.length) return null;
  return (
    <div className="panel">
      <h3>Recent activity</h3>
      <table className="table"><tbody>{data.slice(0, 15).map((a) => <tr key={a.id}><td className="muted" style={{ whiteSpace: 'nowrap' }}>{when(a.at)}</td><td>{a.summary}</td></tr>)}</tbody></table>
    </div>
  );
}

export default function SharingPage(_: PageProps) {
  const [tick, setTick] = useState(0);
  const { data: st } = useLoad(() => collabApi.status(), [tick]);
  return (
    <div className="page">
      <div className="eyebrow">Members &amp; sharing</div>
      <h1>Collaboration and access</h1>
      <p className="muted">Work alone by default; share what you choose. <SignedInAs /></p>
      <Mode reload={() => setTick(tick + 1)} />
      {st?.mode === 'multi' && <Members />}
      <Shares />
      <Sync />
      <Activity />
    </div>
  );
}
