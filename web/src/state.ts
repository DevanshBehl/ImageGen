import { QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, useSyncExternalStore } from "react";
import {
  api, ApiError, type Conversation, type ConversationDetail, type Device, type Host, type Job,
  type Settings,
} from "./api";

export const client = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (count, error) => !(error instanceof ApiError && error.status >= 400) && count < 2,
      staleTime: 5_000,
      // The live connection drives updates; this covers the time when it is down.
      refetchInterval: () => (connection.get() ? false : 10_000),
    },
  },
});

function store<T>(initial: T) {
  let value = initial;
  const listeners = new Set<() => void>();
  return {
    get: () => value,
    set(next: T) {
      if (next !== value) {
        value = next;
        listeners.forEach((f) => f());
      }
    },
    subscribe(f: () => void) {
      listeners.add(f);
      return () => void listeners.delete(f);
    },
  };
}

const connection = store(false);
const toast = store<{ text: string; id: number } | null>(null);

export const useConnected = () => useSyncExternalStore(connection.subscribe, connection.get);
export const useToast = () => useSyncExternalStore(toast.subscribe, toast.get);
export const dismissToast = () => toast.set(null);

export function notify(error: unknown) {
  toast.set({ text: error instanceof Error ? error.message : String(error), id: Date.now() });
}

/** Run an action and show its error, if any. */
export async function attempt<T>(action: () => Promise<T>): Promise<T | undefined> {
  try {
    return await action();
  } catch (error) {
    notify(error);
    return undefined;
  }
}

const get = <T,>(path: string) => () => api<T>("GET", path);

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: get<Device>("/me") });
export const useHost = () => useQuery({ queryKey: ["host"], queryFn: get<Host>("/host") });
export const useSettings = () =>
  useQuery({ queryKey: ["settings"], queryFn: get<Settings>("/settings") });
export const useDevices = () =>
  useQuery({ queryKey: ["devices"], queryFn: get<Device[]>("/devices") });
export const useQueue = () =>
  useQuery({ queryKey: ["queue"], queryFn: get<Job[]>("/jobs?active=true") });
export const useConversations = (search: string) => useQuery({
  queryKey: ["conversations", search],
  queryFn: get<Conversation[]>(`/conversations?q=${encodeURIComponent(search)}`),
  placeholderData: (previous) => previous,
});
export const useConversation = (id: string | null) => useQuery({
  queryKey: ["conversation", id],
  queryFn: get<ConversationDetail>(`/conversations/${id}`),
  enabled: id !== null,
});

/** Keep the cache in step with the Mac. After any gap everything is fetched again. */
export function useLiveUpdates() {
  const queries = useQueryClient();
  useEffect(() => {
    let socket: WebSocket | null = null;
    let timer = 0;
    let silence = 0;
    let delay = 500;
    let closed = false;

    const refresh = (...key: unknown[]) => void queries.invalidateQueries({ queryKey: key });

    const listenForSilence = () => {
      clearTimeout(silence);
      silence = window.setTimeout(() => socket?.close(), 60_000);
    };

    const patchJob = (event: Partial<Job> & { id: string; conversation_id: string }) => {
      const merge = (job: Job) => (job.id === event.id ? { ...job, ...event } : job);
      queries.setQueryData<Job[]>(["queue"], (jobs) => jobs?.map(merge));
      queries.setQueryData<ConversationDetail>(["conversation", event.conversation_id],
        (detail) => detail && { ...detail, jobs: detail.jobs.map(merge) });
      // Steps arrive often and carry all that changed; anything else needs the full record.
      if (event.status !== "running" || event.step == null) {
        refresh("queue");
        refresh("conversation", event.conversation_id);
        refresh("conversations");
        refresh("host");
      }
    };

    const connect = () => {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${location.host}/api/events`);
      socket.onmessage = (message) => {
        listenForSilence();
        const event = JSON.parse(message.data);
        switch (event.type) {
          case "ready":
            delay = 500;
            connection.set(true);
            void queries.invalidateQueries();
            break;
          case "job": {
            const { type: _, ...job } = event;
            patchJob(job);
            break;
          }
          case "conversation":
            refresh("conversations");
            refresh("conversation", event.id);
            break;
          case "queue": case "host": case "devices": case "settings":
            refresh(event.type);
        }
      };
      socket.onclose = () => {
        clearTimeout(silence);
        connection.set(false);
        if (closed) return;
        void queries.invalidateQueries({ queryKey: ["me"] });
        timer = window.setTimeout(connect, delay);
        delay = Math.min(delay * 2, 15_000);
      };
      listenForSilence();
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      clearTimeout(silence);
      socket?.close();
    };
  }, [queries]);
}

/** The Mac's clock, updated every second, so a phone with a wrong clock still shows real times. */
export function useHostClock(active: boolean): number {
  const { data, dataUpdatedAt } = useHost();
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return data ? now + (data.now - dataUpdatedAt) : now;
}

/** The open conversation lives in the address, so back, forward and reload work. */
export function useRoute(): [string | null, (id: string | null) => void] {
  const read = () => location.pathname.match(/^\/c\/([0-9a-f]{32})$/)?.[1] ?? null;
  const [id, setId] = useState(read);
  useEffect(() => {
    const update = () => setId(read());
    addEventListener("popstate", update);
    return () => removeEventListener("popstate", update);
  }, []);
  return [id, (next) => {
    if (next !== read()) history.pushState(null, "", next ? `/c/${next}` : "/");
    setId(next);
  }];
}
