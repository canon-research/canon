import { filterQuery, req } from '../../api';
import type { Filters } from '../../types';
import type { Comparison, Usage } from './types';

/** Fixed parameter order, so the static demo can serve the default comparisons: thinkers first, then the universe filters. */
export const compareApi = {
  compare: (ids: number[], f: Filters) => req<Comparison>('GET', `/compare?thinkers=${ids.join(',')}&${filterQuery(f)}`),
  usage: (ids: number[], person: number, f: Filters) => req<Usage>('GET', `/compare/usage?thinkers=${ids.join(',')}&person=${person}&${filterQuery(f)}`),
};
