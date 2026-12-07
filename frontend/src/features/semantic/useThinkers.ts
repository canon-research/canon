import { useEffect, useState } from 'react';
import { api } from '../../api';

/** The project's thinkers, for pickers. */
export function useThinkers() {
  const [list, setList] = useState<{ id: number; name: string }[]>([]);
  useEffect(() => { api.thinkers().then((t) => setList(t.map((x) => ({ id: x.id, name: x.name })))).catch(() => {}); }, []);
  return list;
}
