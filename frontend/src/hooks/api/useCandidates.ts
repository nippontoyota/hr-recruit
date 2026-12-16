import { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { getCandidates, getCandidateWorkStates, getQueueCounts } from '../../api/candidates';
import type { Candidate, PipelineStage } from '../../types';
import { extractError, isAbortError } from '../../lib/utils';
import { emptyCandidateListQuery, sortCandidateRows, type CandidateListQueryState, type CandidateSortField } from '../../lib/candidateListQuery';

const CANDIDATE_LIST_CACHE_TTL_MS = 60_000;
const CANDIDATE_LIST_CACHE_PREFIX = 'candidate-list-cache:v1:';

type CandidateListCache = {
  data: Candidate[];
  totalCount: number;
  queueCounts?: Record<string, number>;
  cachedAt: number;
};

function candidateListCacheKey(
  page: number,
  limit: number,
  query: CandidateListQueryState,
  stageFilter: PipelineStage | '',
): string {
  let userId = 'anonymous';
  try {
    const storedUser = localStorage.getItem('user');
    const parsed = storedUser ? JSON.parse(storedUser) as { id?: string } : null;
    userId = parsed?.id || userId;
  } catch {
    // A missing or malformed local user should never block the live request.
  }
  return `${CANDIDATE_LIST_CACHE_PREFIX}${userId}:${JSON.stringify({
    page,
    limit,
    query,
    stageFilter,
  })}`;
}

function readCandidateListCache(key: string): CandidateListCache | null {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return null;
    const cached = JSON.parse(raw) as CandidateListCache;
    if (!Array.isArray(cached.data) || typeof cached.totalCount !== 'number' || typeof cached.cachedAt !== 'number') {
      sessionStorage.removeItem(key);
      return null;
    }
    if (Date.now() - cached.cachedAt > CANDIDATE_LIST_CACHE_TTL_MS) {
      sessionStorage.removeItem(key);
      return null;
    }
    return cached;
  } catch {
    return null;
  }
}

function writeCandidateListCache(key: string, data: Candidate[], totalCount: number, queueCounts?: Record<string, number>) {
  try {
    sessionStorage.setItem(key, JSON.stringify({ data, totalCount, queueCounts, cachedAt: Date.now() } satisfies CandidateListCache));
  } catch {
    // Cache is an optional latency optimization; quota/security errors are harmless.
  }
}

export function useCandidatesList(
  initialPage = 1,
  initialLimit = 50,
  initialOverrides?: Partial<CandidateListQueryState>,
) {
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [queueCounts, setQueueCounts] = useState<Record<string, number>>({});
  const queueCountsRef = useRef<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [queuesLoading, setQueuesLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const loadedRef = useRef(false);
  const [page, setPage] = useState(initialPage);
  const [limit] = useState(initialLimit);
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [stageFilter, setStageFilter] = useState<PipelineStage | ''>('');
  const [advancedQuery, setAdvancedQuery] = useState<CandidateListQueryState>(() => ({
    ...emptyCandidateListQuery(),
    ...initialOverrides,
  }));

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedSearch(searchQuery), 250);
    return () => window.clearTimeout(timeout);
  }, [searchQuery]);

  const refetch = useCallback(async (signal?: AbortSignal) => {
    const requestQuery = {
      ...advancedQuery,
      search: debouncedSearch,
      stages: stageFilter ? [stageFilter] : advancedQuery.stages,
    };
    const cacheKey = candidateListCacheKey(page, limit, requestQuery, stageFilter);
    const cached = readCandidateListCache(cacheKey);
    if (cached) {
      setCandidates(cached.data);
      setTotalCount(cached.totalCount);
      if (cached.queueCounts && Object.keys(cached.queueCounts).length > 0) {
        setQueueCounts(cached.queueCounts);
        queueCountsRef.current = cached.queueCounts;
        setQueuesLoading(false);
      }
      setLoadError(null);
      loadedRef.current = true;
    }
    if (!loadedRef.current) {
      setLoading(true);
      setQueuesLoading(true);
    } else {
      setRefreshing(true);
    }
    try {
      // Concurrently fetch candidate rows and global queue counts to eliminate waterfalls and visual flashing
      const [res, countsRes] = await Promise.all([
        getCandidates(page, limit, requestQuery, signal, false),
        getQueueCounts(requestQuery, signal).catch(() => null),
      ]);
      if (signal?.aborted) return;
      const candidateRows = Array.isArray(res.data) ? res.data : [];
      const candidateTotal = typeof res.total_count === 'number' ? res.total_count : candidateRows.length;
      // The fast list response intentionally omits workflow metadata. Keep
      // metadata already painted for the same candidates while the parallel
      // work-state request catches up, so a sort never flashes "Unknown".
      setCandidates((previous) => {
        const previousWorkStates = new Map(previous.map((candidate) => [candidate.id, candidate.work_state]));
        return candidateRows.map((candidate) => ({
          ...candidate,
          work_state: candidate.work_state ?? previousWorkStates.get(candidate.id),
        }));
      });
      setTotalCount(candidateTotal);

      let latestCounts = queueCountsRef.current;
      if (countsRes && typeof countsRes === 'object') {
        latestCounts = countsRes;
        queueCountsRef.current = countsRes;
        setQueueCounts(countsRes);
      }
      setQueuesLoading(false);
      setLoadError(null);
      writeCandidateListCache(cacheKey, candidateRows, candidateTotal, latestCounts);
      loadedRef.current = true;

      void getCandidateWorkStates(candidateRows.map((candidate) => candidate.id), signal)
        .then((workStates) => {
          if (signal?.aborted) return;
          const merged = candidateRows.map((candidate) => ({
            ...candidate,
            work_state: workStates[candidate.id] ?? candidate.work_state,
          }));
          setCandidates(merged);
          writeCandidateListCache(cacheKey, merged, candidateTotal, latestCounts);
        })
        .catch((err) => {
          if (!signal?.aborted && !isAbortError(err)) {
            // Queue metadata is supplementary; the candidate list remains usable.
          }
        });
    } catch (err) {
      if (signal?.aborted || isAbortError(err)) return;
      const message = extractError(err, 'Failed to load candidates');
      if (!message) return;
      setLoadError(message);
      if (!loadedRef.current) {
        setCandidates([]);
        setTotalCount(0);
      }
      toast.error(message);
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
        setQueuesLoading(false);
        setRefreshing(false);
      }
    }
  }, [page, limit, debouncedSearch, stageFilter, advancedQuery]);

  const sortVisibleCandidates = useCallback((field: CandidateSortField, direction: 'asc' | 'desc') => {
    setCandidates((previous) => sortCandidateRows(previous, field, direction));
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refetch(controller.signal);
    return () => controller.abort();
  }, [refetch]);

  return {
    candidates,
    totalCount,
    queueCounts,
    loading,
    queuesLoading,
    refreshing,
    loadError,
    page,
    setPage,
    searchQuery,
    setSearchQuery,
    stageFilter,
    setStageFilter,
    advancedQuery,
    setAdvancedQuery,
    sortVisibleCandidates,
    activeFilterCount: [searchQuery, stageFilter, advancedQuery.stages.length, advancedQuery.offerStatuses.length, advancedQuery.branches.length, advancedQuery.sources.length, advancedQuery.position, advancedQuery.nextActions.length, advancedQuery.createdDate, advancedQuery.sentDate].filter(Boolean).length,
    limit,
    refetch,
  };
}
