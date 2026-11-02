import { cookieFetch } from "./auth-session";
export type ConnectionState = "connecting" | "connected" | "reconnecting" | "closed";
/** Same-origin upgrade proxy sends HttpOnly cookies; no token reaches JavaScript. */
export function connectMessagingSocket(
  path: string,
  onEvent: (frame: Record<string, unknown>) => void,
  onState: (state: ConnectionState) => void,
  onConnected?: () => void,
) {
  let socket: WebSocket | undefined,
    stopped = false,
    attempts = 0;
  let retry: ReturnType<typeof setTimeout> | undefined,
    heartbeat: ReturnType<typeof setInterval> | undefined;
  function connect() {
    if (stopped) return;
    onState(attempts ? "reconnecting" : "connecting");
    const url = new URL(path, window.location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(url);
    socket.onopen = () => {
      if (stopped) {
        socket?.close();
        return;
      }
      attempts = 0;
      onState("connected");
      onConnected?.();
      heartbeat = setInterval(() => {
        if (socket?.readyState === WebSocket.OPEN)
          socket.send(JSON.stringify({ action: path.includes("presence") ? "heartbeat" : "ping" }));
      }, 25000);
    };
    socket.onmessage = (event) => {
      if (stopped) return;
      try {
        const frame = JSON.parse(event.data);
        if (frame && typeof frame === "object") onEvent(frame);
      } catch {
        /* Ignore malformed frames. */
      }
    };
    socket.onclose = (event) => {
      clearInterval(heartbeat);
      if (stopped) return;
      if ([4403, 4404].includes(event.code) || attempts >= 5) {
        onState("closed");
        return;
      }
      onState("reconnecting");
      attempts++;
      retry = setTimeout(
        async () => {
          // A handshake rejection may surface as 1006 in browsers.
          if (event.code === 4401 || event.code === 1006) {
            try {
              const result = await cookieFetch("users/me/");
              if (!result.ok) {
                if (!stopped) onState("closed");
                return;
              }
            } catch {
              /* Retry transient network failures. */
            }
          }
          connect();
        },
        Math.min(1000 * 2 ** (attempts - 1), 15000),
      );
    };
    socket.onerror = () => {
      /* onclose handles reconnect and status. */
    };
  }
  retry = setTimeout(connect, 0);
  return {
    send(frame: object) {
      if (stopped || socket?.readyState !== WebSocket.OPEN) return false;
      socket.send(JSON.stringify(frame));
      return true;
    },
    close() {
      stopped = true;
      clearTimeout(retry);
      clearInterval(heartbeat);
      // Let an in-flight handshake finish: closing CONNECTING aborts it in the browser.
      // onopen closes stopped connections without publishing state or starting timers.
      if (socket?.readyState === WebSocket.OPEN) socket.close();
    },
  };
}
