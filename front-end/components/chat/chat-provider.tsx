"use client";

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { chatApi, decodeHistory, type ChatConversation, type ChatMessage } from "@/lib/chat-api";
import { getSession } from "@/lib/auth-session";
import { ChatLauncher, ChatWorkspace, type ChatWorkspaceProps } from "./chat-workspace";
import styles from "./chat.module.css";

const Context = createContext<ChatWorkspaceProps | null>(null);
const storageKey = (id: string) => `cinebox:chat:v1:${id}`;
export function ChatProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [owner, setOwner] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [conversations, setConversations] = useState<ChatConversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const currentOwner = useRef<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let disposed = false;
    let version = 0;
    async function identify() {
      const request = ++version;
      setReady(false);
      try {
        const user = await getSession();
        if (disposed || request !== version) return;
        const id = user ? String(user.id) : null;
        if (id !== currentOwner.current) {
          controller.current?.abort();
          controller.current = null;
          currentOwner.current = id;
          let saved: ChatConversation[] = [];
          if (id) {
            try {
              saved = decodeHistory(JSON.parse(localStorage.getItem(storageKey(id)) || "[]"));
            } catch {
              /* Unreadable cache does not block chat. */
            }
          }
          setConversations(saved);
          setActiveId(null);
          setDraft("");
          setBusy(false);
          setError("");
          setOwner(id);
        }
        setReady(true);
      } catch {
        if (disposed || request !== version) return;
        controller.current?.abort();
        controller.current = null;
        currentOwner.current = null;
        setOwner(null);
        setConversations([]);
        setActiveId(null);
        setBusy(false);
        setReady(true);
      }
    }
    void identify();
    const changed = () => {
      void identify();
    };
    window.addEventListener("auth-session-changed", changed);
    window.addEventListener("storage", changed);
    window.addEventListener("focus", changed);
    return () => {
      disposed = true;
      window.removeEventListener("storage", changed);
      window.removeEventListener("auth-session-changed", changed);
      window.removeEventListener("focus", changed);
    };
  }, [pathname]);

  useEffect(() => {
    if (!owner || owner !== currentOwner.current) return;
    try {
      localStorage.setItem(storageKey(owner), JSON.stringify(conversations));
    } catch {
      /* In-memory chat remains usable when browser storage is full. */
    }
  }, [owner, conversations]);

  useEffect(() => () => controller.current?.abort(), []);

  useEffect(() => {
    if (!open || pathname === "/chat") return;
    panel.current?.querySelector<HTMLTextAreaElement>("textarea")?.focus();
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        document.querySelector<HTMLButtonElement>('[aria-controls="cinebox-chat-widget"]')?.focus();
      }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [open, pathname]);

  async function send(text: string) {
    if (controller.current || !ready || !owner || !text.trim()) return;
    if (!currentOwner.current) {
      setError("Sign in again to continue this conversation.");
      return;
    }
    const account = owner;
    const abort = new AbortController();
    controller.current = abort;
    const existing = conversations.find((item) => item.id === activeId);
    const id = existing?.id ?? `local-${crypto.randomUUID()}`;
    const assistantId = crypto.randomUUID();
    const userMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", content: text };
    const assistantMessage: ChatMessage = { id: assistantId, role: "assistant", content: "" };
    setActiveId(id);
    setDraft("");
    setError("");
    setBusy(true);
    setConversations((all) =>
      existing
        ? all.map((item) =>
            item.id === id
              ? { ...item, messages: [...item.messages, userMessage, assistantMessage] }
              : item,
          )
        : [{ id, title: text.slice(0, 65), messages: [userMessage, assistantMessage] }, ...all],
    );
    const update = (change: (conversation: ChatConversation) => ChatConversation) => {
      if (currentOwner.current === account && controller.current === abort)
        setConversations((all) => all.map((item) => (item.id === id ? change(item) : item)));
    };
    try {
      await chatApi.send(text, existing?.serverId, abort.signal, {
        conversation: (serverId) => update((item) => ({ ...item, serverId })),
        token: (token) =>
          update((item) => ({
            ...item,
            messages: item.messages.map((message) =>
              message.id === assistantId
                ? { ...message, content: message.content + token }
                : message,
            ),
          })),
        sources: (sources) =>
          update((item) => ({
            ...item,
            messages: item.messages.map((message) =>
              message.id === assistantId ? { ...message, sources } : message,
            ),
          })),
      });
    } catch (caught) {
      update((item) => ({
        ...item,
        messages: item.messages.map((message) =>
          message.id === assistantId
            ? { ...message, status: abort.signal.aborted ? "stopped" : "failed" }
            : message,
        ),
      }));
      if (!abort.signal.aborted && currentOwner.current === account) {
        setError(
          caught instanceof Error
            ? caught.message
            : "The response was interrupted. Please try again.",
        );
        setDraft(text);
      }
    } finally {
      if (controller.current === abort) {
        controller.current = null;
        setBusy(false);
      }
    }
  }

  const props: ChatWorkspaceProps = {
    conversations: ready ? conversations : [],
    active: ready ? (conversations.find((item) => item.id === activeId) ?? null) : null,
    busy,
    error,
    sessionLoading: !ready,
    signedIn: ready && !!owner,
    draft: ready ? draft : "",
    setDraft,
    onSend: (text) => void send(text),
    onStop: () => controller.current?.abort(),
    onNew: () => {
      if (!controller.current) {
        setActiveId(null);
        setDraft("");
        setError("");
      }
    },
    onSelect: (id) => {
      if (!controller.current) {
        setActiveId(id);
        setDraft("");
        setError("");
      }
    },
    onClose: () => setOpen(false),
  };
  return (
    <Context.Provider value={props}>
      {children}
      {pathname !== "/chat" && (
        <>
          {open && ready && !!owner && (
            <div
              ref={panel}
              id="cinebox-chat-widget"
              role="dialog"
              aria-label="CineBox AI assistant"
              className={styles.widget}
            >
              <ChatWorkspace {...props} />
            </div>
          )}
          <ChatLauncher
            open={open}
            onClick={() => {
              if (!ready) return;
              if (!owner) {
                router.push("/login?next=%2Fchat");
                return;
              }
              setOpen((value) => !value);
            }}
          />
        </>
      )}
    </Context.Provider>
  );
}

export function ChatPage() {
  const chat = useContext(Context);
  if (!chat) throw new Error("ChatProvider is missing");
  return (
    <main>
      <ChatWorkspace {...chat} expanded />
    </main>
  );
}
