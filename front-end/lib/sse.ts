export interface ServerEvent {
  event: string;
  data: string;
  id?: string;
}

/** Decode SSE frames even when UTF-8 characters and line endings cross chunks. */
export async function readServerEvents(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: ServerEvent) => void,
  signal?: AbortSignal,
) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let event = "message";
  let data: string[] = [];
  let id: string | undefined;
  const dispatch = () => {
    if (data.length) onEvent({ event, data: data.join("\n"), ...(id === undefined ? {} : { id }) });
    event = "message";
    data = [];
  };
  const line = (value: string) => {
    if (!value) {
      dispatch();
      return;
    }
    if (value.startsWith(":")) return;
    const colon = value.indexOf(":");
    const field = colon < 0 ? value : value.slice(0, colon);
    const raw = colon < 0 ? "" : value.slice(colon + 1);
    const content = raw.startsWith(" ") ? raw.slice(1) : raw;
    if (field === "data") data.push(content);
    else if (field === "event") event = content || "message";
    else if (field === "id" && !content.includes("\0")) id = content;
  };
  const consume = (final: boolean) => {
    while (true) {
      const match = /[\r\n]/.exec(buffer);
      if (!match) break;
      const offset = match.index;
      if (!final && buffer[offset] === "\r" && offset === buffer.length - 1) break;
      const length = buffer[offset] === "\r" && buffer[offset + 1] === "\n" ? 2 : 1;
      line(buffer.slice(0, offset));
      buffer = buffer.slice(offset + length);
    }
    if (final) {
      if (buffer) line(buffer);
      buffer = "";
      dispatch();
    }
  };
  const abort = () => {
    void reader.cancel().catch(() => {});
  };
  signal?.addEventListener("abort", abort, { once: true });
  try {
    signal?.throwIfAborted();
    while (true) {
      const { done, value } = await reader.read();
      signal?.throwIfAborted();
      if (done) {
        buffer += decoder.decode();
        consume(true);
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      consume(false);
    }
  } finally {
    signal?.removeEventListener("abort", abort);
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
