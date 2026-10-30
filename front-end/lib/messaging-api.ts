import { cookieFetch } from "./auth-session";
export interface Member {
  id: string;
  username: string;
}
export interface Message {
  id: number;
  conversation: number;
  sender: string | null;
  sender_username: string | null;
  body: string;
  created_at: string | null;
}
export interface Conversation {
  id: number;
  kind: string;
  name: string;
  members: Member[];
  last_message: Message | null;
  unread_count: number;
}
export interface Page<T> {
  count: number;
  results: T[];
}
async function request<T>(path: string, signal?: AbortSignal, json?: object): Promise<T> {
  const response = await cookieFetch(`chat/${path}`, {
    signal,
    method: json ? "POST" : "GET",
    headers: { "Content-Type": "application/json" },
    ...(json ? { body: JSON.stringify(json) } : {}),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok)
    throw new Error(
      response.status === 401
        ? "Your session expired. Please sign in again."
        : response.status === 403
          ? "This conversation is unavailable. You may be blocked or no longer a member."
          : response.status === 404
            ? "This conversation or member couldn’t be found."
            : "We couldn’t complete that request. Please try again.",
    );
  if (Array.isArray(payload?.data))
    return {
      count: payload.meta?.pagination?.count ?? payload.data.length,
      results: payload.data,
    } as T;
  return (payload?.data ?? payload) as T;
}
export const messagingApi = {
  list: (signal?: AbortSignal) => request<Page<Conversation>>("conversations/", signal),
  history: (id: number, offset = 0, signal?: AbortSignal) =>
    request<Page<Message>>(`conversations/${id}/messages/?limit=30&offset=${offset}`, signal),
  direct: (user_id: string) =>
    request<Conversation>("conversations/direct/", undefined, { user_id }),
  group: (name: string, member_ids: string[]) =>
    request<Conversation>("conversations/group/", undefined, { name, member_ids }),
  online: (ids: string[], signal?: AbortSignal) =>
    request<Page<{ user_id: string; online: boolean }>>(
      `presence/online/?ids=${encodeURIComponent(ids.slice(0, 200).join(","))}`,
      signal,
    ),
};
export function conversationName(conversation: Conversation, ownId: string) {
  return conversation.kind === "group"
    ? conversation.name
    : (conversation.members.find((member) => member.id !== ownId)?.username ?? "Conversation");
}
export function mergeMessages(previous: Message[], incoming: Message[]) {
  return [
    ...new Map([...previous, ...incoming].map((message) => [message.id, message])).values(),
  ].sort((a, b) => a.id - b.id);
}
