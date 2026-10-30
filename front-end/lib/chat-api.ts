import { authenticatedStream, ProfileError } from "./users-api";
import { readServerEvents } from "./sse";

export interface ChatSource {
  tmdb_id: number;
  content_type: "movie" | "tv";
  title: string;
}
export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatSource[];
  status?: "stopped" | "failed";
}
export interface ChatConversation {
  id: string;
  serverId?: string;
  title: string;
  messages: ChatMessage[];
}
const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
export function chatSources(value: unknown): ChatSource[] {
  return Array.isArray(value)
    ? value.filter(
        (item): item is ChatSource =>
          record(item) &&
          Number.isSafeInteger(item.tmdb_id) &&
          Number(item.tmdb_id) > 0 &&
          ["movie", "tv"].includes(String(item.content_type)) &&
          typeof item.title === "string",
      )
    : [];
}

export function decodeHistory(payload: unknown): ChatConversation[] {
  const root = record(payload) && "data" in payload ? payload.data : payload;
  const rows = Array.isArray(root) ? root : record(root) ? root.conversations : null;
  if (!Array.isArray(rows)) throw new Error("Saved chat history is unavailable in this format.");
  return rows.map((row, index) => {
    if (!record(row)) throw new Error("The chat history response couldn’t be read.");
    const id = row.conversation_id ?? row.id;
    if (typeof id !== "string" || !Array.isArray(row.messages))
      throw new Error("The chat history response couldn’t be read.");
    const messages = row.messages.map((message, messageIndex): ChatMessage => {
      if (
        !record(message) ||
        !["user", "assistant"].includes(String(message.role)) ||
        typeof message.content !== "string"
      )
        throw new Error("The chat history response couldn’t be read.");
      return {
        id: typeof message.id === "string" ? message.id : `${id}-${messageIndex}`,
        role: message.role as ChatMessage["role"],
        content: message.content,
        sources: chatSources(message.sources),
        ...(message.status === "stopped" || message.status === "failed"
          ? { status: message.status }
          : {}),
      };
    });
    return {
      id,
      serverId:
        typeof row.serverId === "string" ? row.serverId : id.startsWith("local-") ? undefined : id,
      title:
        typeof row.title === "string"
          ? row.title
          : messages.find((item) => item.role === "user")?.content.slice(0, 65) ||
            `Conversation ${index + 1}`,
      messages,
    };
  });
}

export const chatApi = {
  async send(
    message: string,
    conversationId: string | undefined,
    signal: AbortSignal,
    callbacks: {
      conversation: (id: string) => void;
      token: (token: string) => void;
      sources: (sources: ChatSource[]) => void;
    },
  ) {
    const response = await authenticatedStream(
      "ai/chat/",
      { message, ...(conversationId ? { conversation_id: conversationId } : {}) },
      signal,
    );
    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      const detail = payload?.errors?.detail ?? payload?.detail ?? payload?.message;
      throw new ProfileError(
        response.status,
        response.status === 429
          ? "You’ve sent several messages. Please wait a moment and try again."
          : typeof detail === "string"
            ? detail
            : "CineBox AI couldn’t respond. Please try again.",
      );
    }
    if (!response.body || !response.headers.get("content-type")?.includes("text/event-stream"))
      throw new Error("The AI service didn’t return a chat stream. Please try again.");
    let received = false;
    await readServerEvents(
      response.body,
      (event) => {
        if (event.data === "[DONE]" || event.event === "done") return;
        if (!["conversation_id", "sources", "message", "error"].includes(event.event)) return;
        let data: unknown;
        try {
          data = JSON.parse(event.data);
        } catch {
          throw new Error("The AI response was interrupted by an invalid event.");
        }
        if (event.event === "error")
          throw new Error(
            record(data) && typeof data.message === "string"
              ? data.message
              : "The AI response was interrupted. Please try again.",
          );
        if (event.event === "conversation_id") {
          if (!record(data) || typeof data.conversation_id !== "string" || !data.conversation_id)
            throw new Error("The AI service returned an invalid conversation ID.");
          callbacks.conversation(data.conversation_id);
        } else if (event.event === "sources") callbacks.sources(chatSources(data));
        else {
          if (!record(data) || typeof data.token !== "string")
            throw new Error("The AI service returned an invalid message.");
          received ||= Boolean(data.token);
          callbacks.token(data.token);
        }
      },
      signal,
    );
    if (!received) throw new Error("No reply was received. Please try again.");
  },
};
