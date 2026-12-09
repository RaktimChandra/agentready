import { useEffect, useState } from 'react';

import type {
  ExplorerIndex,
  ExplorerInstance,
  GatesFile,
  LeaderboardFile,
  ReposFile,
  Summary,
} from './types';

/** Absolute URL of a file under public/data, honouring the deploy base path. */
export function dataUrl(path: string): string {
  return `${import.meta.env.BASE_URL}data/${path}`;
}

export class DataError extends Error {
  constructor(
    readonly path: string,
    readonly detail: string,
  ) {
    super(`Could not load data/${path}: ${detail}`);
    this.name = 'DataError';
  }
}

const cache = new Map<string, Promise<unknown>>();

/** Fetch and parse a JSON data file once per session; concurrent callers share the request. */
export function loadJson<T>(path: string): Promise<T> {
  let pending = cache.get(path);
  if (!pending) {
    pending = fetch(dataUrl(path), { headers: { Accept: 'application/json' } })
      .then(async (res) => {
        if (!res.ok) throw new DataError(path, `HTTP ${res.status}`);
        const body: unknown = await res.json();
        if (typeof body !== 'object' || body === null || !('schema_version' in body)) {
          throw new DataError(path, 'missing schema_version');
        }
        return body;
      })
      .catch((err: unknown) => {
        cache.delete(path);
        throw err instanceof DataError ? err : new DataError(path, String(err));
      });
    cache.set(path, pending);
  }
  return pending as Promise<T>;
}

export type Resource<T> =
  { status: 'loading' } | { status: 'error'; error: Error } | { status: 'ready'; data: T };

export function useJson<T>(path: string | null): Resource<T> {
  const [state, setState] = useState<{ path: string | null; res: Resource<T> }>({
    path,
    res: { status: 'loading' },
  });

  useEffect(() => {
    if (path === null) return;
    let live = true;
    loadJson<T>(path).then(
      (data) => live && setState({ path, res: { status: 'ready', data } }),
      (error: Error) => live && setState({ path, res: { status: 'error', error } }),
    );
    return () => {
      live = false;
    };
  }, [path]);

  // While a new path is loading, never show the previous path's data.
  return state.path === path ? state.res : { status: 'loading' };
}

export const useSummary = () => useJson<Summary>('summary.json');
export const useLeaderboard = () => useJson<LeaderboardFile>('leaderboard.json');
export const useGates = () => useJson<GatesFile>('gates.json');
export const useRepos = () => useJson<ReposFile>('repos.json');
export const useExplorerIndex = () => useJson<ExplorerIndex>('explorer/index.json');
export const useInstance = (id: string | null) =>
  useJson<ExplorerInstance>(id ? `explorer/${encodeURIComponent(id)}.json` : null);

/** Combine several resources: ready only when all are ready, error if any failed. */
export function all<T extends readonly Resource<unknown>[]>(
  ...resources: T
): Resource<{ [K in keyof T]: T[K] extends Resource<infer U> ? U : never }> {
  const failed = resources.find((r) => r.status === 'error');
  if (failed && failed.status === 'error') return failed;
  if (resources.some((r) => r.status === 'loading')) return { status: 'loading' };
  const data = resources.map((r) => (r.status === 'ready' ? r.data : undefined));
  return {
    status: 'ready',
    data: data as { [K in keyof T]: T[K] extends Resource<infer U> ? U : never },
  };
}
