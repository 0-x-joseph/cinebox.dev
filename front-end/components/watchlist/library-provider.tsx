"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { usePathname } from "next/navigation";
import { ProfileError } from "@/lib/users-api";
import { loadMediaLibrary, type Library } from "@/lib/library-api";
import type { MediaItem } from "@/lib/media-api";

const Context = createContext<{
  data: Library | null;
  state: "loading" | "guest" | "ready" | "error";
  refresh: () => Promise<void>;
  run: (key: string, action: () => Promise<unknown>) => Promise<boolean>;
} | null>(null);

export function LibraryProvider({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [data, setData] = useState<Library | null>(null);
  const [state, setState] = useState<"loading" | "guest" | "ready" | "error">("loading");
  const generation = useRef(0);
  const locks = useRef(new Set<string>());
  const refresh = useCallback(async () => {
    const version = ++generation.current;
    setState("loading");
    try {
      const result = await loadMediaLibrary(path);
      if (version !== generation.current) return;
      if (!result || !Array.isArray(result.saved) || !Array.isArray(result.reactions))
        throw new Error("Invalid library response");
      setData(result);
      setState("ready");
    } catch (error) {
      if (version === generation.current) {
        setData(null);
        setState(error instanceof ProfileError && error.status === 401 ? "guest" : "error");
      }
    }
  }, [path]);
  const invalidate = useCallback(() => {
    generation.current++;
  }, []);
  useEffect(() => {
    // The subscription also handles sign-out in another tab.
    const frame = requestAnimationFrame(() => void refresh());
    const update = () => void refresh();
    window.addEventListener("auth-session-changed", update);
    window.addEventListener("storage", update);
    return () => {
      cancelAnimationFrame(frame);
      invalidate();
      window.removeEventListener("storage", update);
      window.removeEventListener("auth-session-changed", update);
    };
  }, [path, refresh, invalidate]);
  async function run(key: string, action: () => Promise<unknown>) {
    if (locks.current.has(key)) return false;
    locks.current.add(key);
    try {
      await action();
      await refresh();
      return true;
    } catch (error) {
      await refresh();
      throw error;
    } finally {
      locks.current.delete(key);
    }
  }
  return <Context.Provider value={{ data, state, refresh, run }}>{children}</Context.Provider>;
}

export function useLibrary() {
  const context = useContext(Context);
  if (!context) throw new Error("LibraryProvider is missing");
  return context;
}
export function mediaKey(media: MediaItem) {
  return `${media.media_type}:${media.tmdb_id}`;
}
export function libraryEntry(entries: Library["saved"] | undefined, media: MediaItem) {
  return entries?.find(
    (entry) =>
      entry.media__tmdb_id === media.tmdb_id && entry.media__media_type === media.media_type,
  );
}
