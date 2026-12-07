import type { ThinkerTabProps } from '../registry';
import Comments from './Comments';

export default function ThinkerComments({ thinkerId }: ThinkerTabProps) {
  return (
    <div style={{ maxWidth: 760 }}>
      <p className="muted">Notes and questions about this thinker, shared with everyone on the project.</p>
      <Comments entity="thinker" id={thinkerId} />
    </div>
  );
}
