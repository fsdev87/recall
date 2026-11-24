"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export interface Loaded<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  /** Fetches again and keeps the old data on screen meanwhile. */
  reload: () => Promise<void>;
  setData: (value: T) => void;
}

/** Loads data on mount and whenever `deps` change. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []): Loaded<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<unknown>();
  const [loading, setLoading] = useState(true);
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const call = ++latest.current;
    setLoading(true);
    setError(undefined);
    try {
      const value = await load();
      if (call === latest.current) setData(value);
    } catch (err) {
      if (call === latest.current) setError(err);
    } finally {
      if (call === latest.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { data, error, loading, reload, setData };
}

/** Runs one action at a time and keeps its error for display. */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>();

  const run = useCallback(async <T,>(key: string, action: () => Promise<T>): Promise<T | undefined> => {
    setBusy(key);
    setError(undefined);
    try {
      return await action();
    } catch (err) {
      setError(err);
      return undefined;
    } finally {
      setBusy(null);
    }
  }, []);

  return { busy, error, run, clearError: () => setError(undefined) };
}

/** Set by the entry page after a delete, read once by the timeline to say what happened. */
export const DELETED_KEY = "recall:deleted-entry";

/** Tells the nav to refresh the inbox count after something changed. */
export function notifyInboxChanged() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event("recall:inbox-changed"));
}
