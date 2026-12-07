import { useState } from 'react';
import { storeProjectId } from '../../api';
import { ErrorNote } from '../../common';
import type { PageProps } from '../registry';
import { useAction } from '../ui';
import { collabApi, setToken } from './api';
import './collab.css';

export default function JoinPage({ query }: PageProps) {
  const [token, setTok] = useState(query.get('token') || '');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [done, setDone] = useState<{ token: string | null; project: string; role: string; pid: number } | null>(null);
  const { busy, err, run } = useAction();
  const join = async (e: React.FormEvent) => {
    e.preventDefault();
    const r = await run('join', () => collabApi.join(token.trim(), name, email));
    if (!r) return;
    if (r.token) setToken(r.token);
    storeProjectId(r.project.id);
    setDone({ token: r.token, project: r.project.name, role: r.role, pid: r.project.id });
  };
  return (
    <div className="page" style={{ maxWidth: 560 }}>
      <div className="eyebrow">Join a project</div>
      <h1>You have been invited</h1>
      {done ? (
        <div className="panel">
          <p>You joined <b>{done.project}</b> as {done.role}.</p>
          {done.token && <>
            <p className="muted">This is your personal access token. This browser has saved it; copy it somewhere safe to sign in from another browser. It is not shown again.</p>
            <div className="collab-token">{done.token}</div></>}
          <p><button className="btn" onClick={() => { window.location.hash = '#/'; window.location.reload(); }}>Open the project</button></p>
        </div>
      ) : (
        <form className="panel" onSubmit={join}>
          <p className="muted">Canon keeps research on its owner's machine. This invitation gives you access to one project, with the role the owner chose.</p>
          <label>Invitation code<input value={token} onChange={(e) => setTok(e.target.value)} required /></label>
          <label>Your name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Shown next to your comments" /></label>
          <label>Email (optional)<input value={email} onChange={(e) => setEmail(e.target.value)} type="email" /></label>
          <ErrorNote e={err} />
          <p><button className="btn" disabled={!!busy || !token.trim()}>Join</button></p>
        </form>
      )}
    </div>
  );
}
