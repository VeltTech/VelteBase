"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";

interface Poll<T> {
  data: T | null;
  error: ApiError | null;
  /** True until the first answer (or failure) arrives. */
  loading: boolean;
  refresh: () => Promise<void>;
}

interface Answer<T> {
  key: string | null;
  data: T | null;
  error: ApiError | null;
}

/**
 * Load something now, then keep it fresh. The screen only re-renders when the
 * answer actually changes, so polling never disturbs someone who is reading or
 * selecting text. Polling pauses while the browser tab is hidden.
 */
export function usePoll<T>(
  key: string | null,
  load: () => Promise<T>,
  /** A fixed interval, or one chosen from the latest answer. */
  everyMs: number | ((data: T | null) => number),
): Poll<T> {
  const [answer, setAnswer] = useState<Answer<T>>({
    key: null,
    data: null,
    error: null,
  });
  const loader = useRef(load);
  const wanted = useRef(key);
  const snapshot = useRef("");
  const generation = useRef(0);
  const pending = useRef(false);
  useEffect(() => {
    loader.current = load;
  });

  const run = useCallback(async (forKey: string | null, force = false) => {
    if (forKey === null || (pending.current && !force)) return;
    const version = ++generation.current;
    pending.current = true;
    try {
      const data = await loader.current();
      if (wanted.current !== forKey || version !== generation.current) return;
      const text = forKey + JSON.stringify(data);
      if (text === snapshot.current) return;
      snapshot.current = text;
      setAnswer({ key: forKey, data, error: null });
    } catch (caught) {
      if (wanted.current !== forKey || version !== generation.current) return;
      const error =
        caught instanceof ApiError
          ? caught
          : new ApiError("Something went wrong. Try again.", 0);
      const text = forKey + "!" + error.message;
      if (text === snapshot.current) return;
      snapshot.current = text;
      // Keep showing the last good answer; the caller decides how to warn.
      setAnswer((previous) => ({
        key: forKey,
        data:
          previous.key === forKey && ![401, 403, 404].includes(error.status)
            ? previous.data
            : null,
        error,
      }));
    } finally {
      if (version === generation.current) pending.current = false;
    }
  }, []);

  // While the key is changing, never show the previous key's answer.
  const current = answer.key === key && key !== null;
  const every =
    typeof everyMs === "function"
      ? everyMs(current ? answer.data : null)
      : everyMs;

  useEffect(() => {
    if (wanted.current !== key) snapshot.current = "";
    wanted.current = key;
    if (key === null) return;
    run(key);
    return () => {
      // Invalidate the latest outstanding request, including manual refreshes.
      generation.current += 1;
      pending.current = false;
    };
  }, [key, run]);

  // Changing the cadence after the first answer must not refetch it immediately.
  useEffect(() => {
    if (key === null) return;
    const timer = setInterval(() => {
      if (!document.hidden) run(key);
    }, every);
    const onVisible = () => {
      if (!document.hidden) run(key);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [key, every, run]);

  const refresh = useCallback(() => run(key, true), [run, key]);
  return {
    data: current ? answer.data : null,
    error: current ? answer.error : null,
    loading: key !== null && !current,
    refresh,
  };
}

/** A clock that ticks once a second while `running`. */
export function useNow(running: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running]);
  return now;
}
