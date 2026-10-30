import { cookieFetch, getSession } from "./auth-session";

export interface InboxNotification {
  id: number;
  event_type: string;
  actor: { username: string; display_name: string } | null;
  subject: {
    kind: string;
    available: boolean;
    title?: string | null;
    excerpt?: string | null;
    parent_id?: number | null;
    media?: { title: string } | null;
  };
  read: boolean;
  timestamp: string;
}
export interface NotificationPage {
  results: InboxNotification[];
  next: string | null;
}

async function request<T>(path: string, method = "GET", signal?: AbortSignal): Promise<T> {
  signal?.throwIfAborted();
  if (!(await getSession())) {
    window.dispatchEvent(new Event("auth-session-changed"));
    throw new Error("Your session expired. Please sign in again.");
  }
  signal?.throwIfAborted();
  const response = await cookieFetch(`notifications/${path}`, { method, signal });
  if (!response.ok)
    throw new Error(
      response.status === 401
        ? "Your session expired. Please sign in again."
        : "Couldn’t update notifications. Please try again.",
    );
  const payload = await response.json();
  if (payload?.success === false)
    throw new Error("Couldn’t update notifications. Please try again.");
  if (Array.isArray(payload?.data) && payload.meta?.pagination) {
    return { results: payload.data, next: payload.meta.pagination.next ?? null } as T;
  }
  return (payload && "data" in payload ? payload.data : payload) as T;
}
export const notificationsApi = {
  list: async (page = 1, signal?: AbortSignal): Promise<NotificationPage> => {
    const result = await request<NotificationPage | InboxNotification[]>(
      `?page=${page}`,
      "GET",
      signal,
    );
    if (Array.isArray(result)) return { results: result, next: null };
    if (!result || !Array.isArray(result.results))
      throw new Error("Couldn’t read the notification list. Please try again.");
    return { results: result.results, next: result.next ?? null };
  },
  count: (signal?: AbortSignal) =>
    request<{ unread_count: number }>("unread-count/", "GET", signal),
  read: (id: number) => request<{ id: number; read: boolean }>(`${id}/read/`, "POST"),
  readAll: () => request<{ updated: number }>("read-all/", "POST"),
};
