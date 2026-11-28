import { useMemo } from 'react';
import { useServiceQuery } from './useServiceQuery';
import { allRegions } from '@/utils/india';

/**
 * Every Indian state, with the district lists the data source knows. A state without a list gets an
 * empty one, and the form asks the farmer to type the district instead.
 */
export function useRegions() {
  const q = useServiceQuery((s) => s.farms.listRegions(), []);
  const regions = useMemo(() => allRegions(q.data ?? []), [q.data]);
  return { regions, loading: q.loading };
}
