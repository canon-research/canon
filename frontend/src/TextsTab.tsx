import type { WorkSummary } from './types';
import { ReaderTarget } from './common';

export default function TextsTab({ works, openReader }: { works: WorkSummary[]; openReader: (t: ReaderTarget) => void }) {
  return (
    <table className="table">
      <thead><tr><th>Title</th><th className="num">Year</th><th>Kind</th><th className="num">Pages</th><th className="num">Events</th><th className="num">Persons</th></tr></thead>
      <tbody>
        {works.map((w) => (
          <tr key={w.id} onClick={() => openReader({ workId: w.id, page: 1 })}>
            <td>{w.title}<div className="muted small">{w.filename}</div></td>
            <td className="num">{w.year ?? ''}</td><td>{w.kind}</td><td className="num">{w.pages}</td><td className="num">{w.events}</td><td className="num">{w.persons}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
