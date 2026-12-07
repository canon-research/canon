import { IS_STATIC } from '../../api';
import { ErrorNote } from '../../common';
import type { PageProps } from '../registry';
import { useLoad } from '../ui';
import { collabApi } from './api';
import SnapshotView from './SnapshotView';
import './collab.css';

/** #/s/<token>: a shared snapshot, read-only. */
export default function ShareViewer({ seg }: PageProps) {
  const token = seg[1] || '';
  const { data, err, loading } = useLoad(() => collabApi.shared(token), [token]);
  return (
    <div className="page">
      <div className="eyebrow">Shared {data ? data.kind : 'view'} · read-only snapshot</div>
      <h1>{data ? data.title : 'Shared view'}</h1>
      <ErrorNote e={err} />
      {loading && <p className="muted">Loading…</p>}
      {data && (<>
        <p className="muted">Shared by {data.created_by} on {data.created_at ? new Date(data.created_at).toLocaleDateString() : ''}. This is a frozen copy: it does not change when the source does.
          {!IS_STATIC && <>{' '}<a className="link" href={collabApi.htmlUrl(token)} target="_blank" rel="noreferrer">Open as a standalone HTML page</a></>}</p>
        <SnapshotView snapshot={data.snapshot} />
      </>)}
    </div>
  );
}
