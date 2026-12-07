import { useLoad } from '../ui';
import { collabApi } from './api';
import './collab.css';

/** "Signed in as <name> · owner" in multi-user mode; nothing in single-user mode. */
export default function SignedInAs() {
  const { data } = useLoad(() => collabApi.me(), []);
  if (!data || !data.auth_enabled) return null;
  return <span className="collab-who">{data.user ? <>Signed in as <b>{data.user.name}</b> · {data.role || 'no access to this project'}{data.user.is_admin ? ' · admin' : ''}</> : <>Not signed in</>}</span>;
}
