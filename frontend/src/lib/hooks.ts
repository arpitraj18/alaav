import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api";

/**
 * Load something now and again every few seconds.
 *
 * The app has no push channel; screens stay current by asking again.
 * `restartOn` reloads immediately when its value changes (a different case
 * was selected, say).
 */
export function usePolling<T>(
  load: () => Promise<T>,
  everyMs: number,
  options: { enabled?: boolean; restartOn?: unknown } = {},
) {
  const { enabled = true, restartOn } = options;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  // Always call the latest `load` without restarting the timer on every render.
  const latestLoad = useRef(load);
  latestLoad.current = load;

  const refresh = useCallback(async () => {
    try {
      setData(await latestLoad.current());
      setError(null);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem : new ApiError(0, "error", String(problem)));
    }
  }, []);

  useEffect(() => {
    if (!enabled) return;
    void refresh();
    const timer = setInterval(() => void refresh(), everyMs);
    return () => clearInterval(timer);
  }, [enabled, everyMs, refresh, restartOn]);

  return { data, error, refresh, setData };
}

/** The current time in whole seconds, re-rendering once a second. For countdowns. */
export function useNow(): number {
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));
  useEffect(() => {
    const timer = setInterval(() => setNow(Math.floor(Date.now() / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

/** The parts of the address after "#/", e.g. "#/track/abc" gives ["track", "abc"]. */
export function useRoute(): string[] {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const changed = () => {
      setHash(location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);
  return hash.replace(/^#\/?/, "").split("/").filter(Boolean);
}

/**
 * Ask the phone not to dim or lock the screen while `active` is true.
 * A volunteer on shift needs the page awake to see offers and send pings.
 * Not every browser supports this; where it doesn't, nothing happens.
 */
export function useAwakeScreen(active: boolean): void {
  useEffect(() => {
    if (!active || !("wakeLock" in navigator)) return;
    let lock: WakeLockSentinel | null = null;
    let cancelled = false;

    const request = () =>
      navigator.wakeLock
        .request("screen")
        .then((granted) => {
          if (cancelled) void granted.release();
          else lock = granted;
        })
        .catch(() => {}); // refused, e.g. on low battery

    void request();
    // The lock is dropped when the page is hidden; take it again on return.
    const visible = () => document.visibilityState === "visible" && void request();
    document.addEventListener("visibilitychange", visible);
    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", visible);
      void lock?.release();
    };
  }, [active]);
}
