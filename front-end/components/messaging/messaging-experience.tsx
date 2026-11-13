"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "@/components/ui/app-link";
import Image from "next/image";
import {
  ArrowUpRight,
  Check,
  ChevronLeft,
  Info,
  MessageCircle,
  Plus,
  Search,
  Send,
  Users,
  X,
} from "lucide-react";
import { getSession, type SessionUser } from "@/lib/auth-session";
import { avatarUrl, usersApi, type PublicProfile } from "@/lib/users-api";
import {
  conversationName,
  mergeMessages,
  messagingApi,
  type Conversation,
  type Member,
  type Message,
} from "@/lib/messaging-api";
import { connectMessagingSocket, type ConnectionState } from "@/lib/messaging-socket";
import { AiMessages } from "@/components/ui/ai-messages";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import styles from "./messaging.module.css";

function Avatar({
  name,
  src,
  online,
  large = false,
}: {
  name: string;
  src?: string | null;
  online?: boolean;
  large?: boolean;
}) {
  const [failed, setFailed] = useState(false);
  return (
    <span className={`${styles.avatar} ${large ? styles.largeAvatar : ""}`}>
      {src && !failed ? (
        <Image
          src={src}
          alt=""
          fill
          sizes={large ? "100px" : "44px"}
          unoptimized
          onError={() => setFailed(true)}
        />
      ) : (
        name.slice(0, 2).toUpperCase()
      )}
      {online !== undefined && (
        <i data-online={online} aria-label={online ? "Online" : "Offline"} />
      )}
    </span>
  );
}
const time = (value: string | null) =>
  value && !Number.isNaN(Date.parse(value))
    ? new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : "";

export function MessagingExperience() {
  const [user, setUser] = useState<SessionUser | null>(null),
    [ready, setReady] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    let live = true,
      version = 0;
    const load = () => {
      const id = ++version;
      void getSession()
        .then((value) => {
          if (live && version === id) {
            setUser(value);
            setReady(true);
            setError("");
          }
        })
        .catch(() => {
          if (live && version === id) {
            setUser(null);
            setReady(true);
            setError("We couldn’t check your session. Reload to try again.");
          }
        });
    };
    const changed = () => {
      setUser(null);
      setReady(false);
      load();
    };
    const storage = (event: StorageEvent) => {
      if (event.key === "auth-session-event" || event.key === null) changed();
    };
    load();
    window.addEventListener("auth-session-changed", changed);
    window.addEventListener("storage", storage);
    return () => {
      live = false;
      window.removeEventListener("auth-session-changed", changed);
      window.removeEventListener("storage", storage);
    };
  }, []);
  if (!ready || !user)
    return (
      <main className={styles.gate}>
        {!ready ? (
          <p role="status">Opening your inbox…</p>
        ) : (
          <>
            <MessageCircle size={40} />
            <h1>Your conversations, together.</h1>
            <p>{error || "Sign in to message your friends and create groups."}</p>
            <Link href="/login?next=%2Fchat-user">Sign in to messages</Link>
            <Link href="/home" prefetch={false}>
              Back to home
            </Link>
          </>
        )}
      </main>
    );
  return <Inbox key={String(user.id)} user={user} />;
}

function NewConversation({
  ownId,
  onClose,
  onCreated,
}: {
  ownId: string;
  onClose: () => void;
  onCreated: (conversation: Conversation) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [group, setGroup] = useState(false),
    [name, setName] = useState(""),
    [query, setQuery] = useState(() => new URLSearchParams(window.location.search).get("to") || "");
  const [members, setMembers] = useState<PublicProfile[]>([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  async function find(event: FormEvent) {
    event.preventDefault();
    if (!query.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const person = await usersApi.public(query.trim().replace(/^@/, ""));
      if (!person) throw new Error("Member not found.");
      if (String(person.id) === ownId)
        throw new Error("Choose another member to start a conversation.");
      setMembers((current) =>
        group ? [...new Map([...current, person].map((p) => [p.id, p])).values()] : [person],
      );
      setQuery("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Member not found.");
    } finally {
      setBusy(false);
    }
  }
  async function create() {
    setBusy(true);
    setError("");
    try {
      const conversation = group
        ? await messagingApi.group(
            name.trim(),
            members.map((m) => String(m.id)),
          )
        : await messagingApi.direct(String(members[0].id));
      onCreated(conversation);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t start the conversation.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog ref={dialog} className={styles.dialog} onCancel={onClose} onClose={onClose}>
      <header>
        <h2>New conversation</h2>
        <Button variant="ghost" aria-label="Close new conversation" onClick={onClose}>
          <X size={20} />
        </Button>
      </header>
      <div className={styles.tabs}>
        <Button
          variant="ghost"
          aria-pressed={!group}
          onClick={() => {
            setGroup(false);
            setMembers((m) => m.slice(0, 1));
          }}
        >
          Direct message
        </Button>
        <Button variant="ghost" aria-pressed={group} onClick={() => setGroup(true)}>
          Create a group
        </Button>
      </div>
      {group && (
        <label>
          Group name
          <Input
            value={name}
            maxLength={255}
            onChange={(e) => setName(e.target.value)}
            placeholder="The Friday film club"
          />
        </label>
      )}
      <form onSubmit={find}>
        <label>
          Find a member by username
          <div className={styles.lookup}>
            <Input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="@username"
            />
            <Button
              variant="ghost"
              disabled={busy || !query.trim()}
              type="submit"
              aria-label="Find member"
            >
              <Search size={18} />
            </Button>
          </div>
        </label>
      </form>
      <div className={styles.chosen}>
        {members.map((member) => (
          <div key={member.id}>
            <Avatar name={member.username} src={avatarUrl(member.avatar)} />
            <span>
              {member.display_name || member.username}
              <small>@{member.username}</small>
            </span>
            <Button
              variant="ghost"
              aria-label={`Remove ${member.username}`}
              onClick={() => setMembers((all) => all.filter((m) => m.id !== member.id))}
            >
              <X size={15} />
            </Button>
          </div>
        ))}
      </div>
      {error && <FeedbackAlert tone="error">{error}</FeedbackAlert>}
      <Button
        variant="ghost"
        className={styles.primary}
        disabled={busy || !members.length || (group && !name.trim())}
        onClick={() => void create()}
      >
        {busy ? "Please wait…" : group ? "Create group" : "Start conversation"}
        <ArrowUpRight size={16} />
      </Button>
    </dialog>
  );
}

function Inbox({ user }: { user: SessionUser }) {
  const ownId = String(user.id);
  const [conversations, setConversations] = useState<Conversation[]>([]),
    [selected, setSelected] = useState<number | null>(null);
  const [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [query, setQuery] = useState(""),
    [creating, setCreating] = useState(false),
    [info, setInfo] = useState(false);
  const [online, setOnline] = useState<Record<string, boolean>>({}),
    [presenceReady, setPresenceReady] = useState(false);
  const [reload, setReload] = useState(0);
  const presenceRevision = useRef(0);
  useEffect(() => {
    const controller = new AbortController();
    let running = false;
    async function load() {
      if (running) return;
      running = true;
      try {
        const data = await messagingApi.list(controller.signal);
        if (!controller.signal.aborted) {
          setConversations(data.results);
          setError("");
        }
      } catch (e) {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : "Inbox unavailable.");
      } finally {
        running = false;
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void load();
    const interval = setInterval(() => void load(), 15000);
    return () => {
      controller.abort();
      clearInterval(interval);
    };
  }, [reload]);
  useEffect(() => {
    const timer = setTimeout(() => {
      if (new URLSearchParams(window.location.search).get("to")) setCreating(true);
    }, 0);
    return () => clearTimeout(timer);
  }, []);
  const memberIds = [...new Set(conversations.flatMap((c) => c.members.map((m) => m.id)))]
    .sort()
    .join(",");
  useEffect(() => {
    const controller = new AbortController();
    async function snapshot() {
      const id = ++presenceRevision.current;
      if (!memberIds || !presenceReady) return;
      try {
        const ids = memberIds.split(",");
        const pages = await Promise.all(
          Array.from({ length: Math.ceil(ids.length / 200) }, (_, i) =>
            messagingApi.online(ids.slice(i * 200, i * 200 + 200), controller.signal),
          ),
        );
        if (!controller.signal.aborted && presenceRevision.current === id)
          setOnline(
            Object.fromEntries(pages.flatMap((p) => p.results).map((p) => [p.user_id, p.online])),
          );
      } catch {
        /* Unknown presence stays neutral. */
      }
    }
    void snapshot();
    return () => controller.abort();
  }, [memberIds, presenceReady]);
  useEffect(() => {
    const socket = connectMessagingSocket(
      "/ws/presence/",
      (frame) => {
        if (frame.type === "presence" && typeof frame.user_id === "string") {
          presenceRevision.current++;
          setOnline((current) => ({
            ...current,
            [frame.user_id as string]: frame.event === "online",
          }));
        }
      },
      (state) => {
        setPresenceReady(state === "connected");
        if (state !== "connected") setOnline({});
      },
    );
    return () => socket.close();
  }, []);
  const current = conversations.find((c) => c.id === selected);
  function created(conversation: Conversation) {
    setConversations((all) => [conversation, ...all.filter((c) => c.id !== conversation.id)]);
    setSelected(conversation.id);
    setCreating(false);
  }
  function received(message: Message) {
    setConversations((all) =>
      all
        .map((c) => (c.id === message.conversation ? { ...c, last_message: message } : c))
        .sort((a, b) => (b.last_message?.id ?? 0) - (a.last_message?.id ?? 0)),
    );
  }
  return (
    <main className={styles.page}>
      <div className={styles.shell} data-selected={!!current}>
        <aside className={styles.inbox}>
          <div className={styles.inboxHeading}>
            <div>
              <p className={styles.eyebrow}>YOUR CIRCLE</p>
              <h1>
                Messages<span>.</span>
              </h1>
            </div>
            <Button
              variant="ghost"
              className={styles.icon}
              aria-label="New conversation"
              onClick={() => setCreating(true)}
            >
              <Plus size={21} />
            </Button>
          </div>
          <label className={styles.search}>
            <Search size={16} />
            <Input
              aria-label="Search conversations"
              placeholder="Search your inbox"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          <div className={styles.list}>
            {loading && (
              <p role="status" className={styles.notice}>
                Loading conversations…
              </p>
            )}
            {error && (
              <FeedbackAlert tone="error">
                {error}
                <Button
                  variant="ghost"
                  onClick={() => {
                    setLoading(true);
                    setReload((n) => n + 1);
                  }}
                >
                  Try again
                </Button>
              </FeedbackAlert>
            )}
            {!loading && !error && !conversations.length && (
              <p className={styles.notice}>
                A great conversation starts with hello. Find a friend to get started.
              </p>
            )}
            {conversations
              .filter((c) => conversationName(c, ownId).toLowerCase().includes(query.toLowerCase()))
              .map((c) => {
                const title = conversationName(c, ownId),
                  other = c.members.find((m) => m.id !== ownId);
                return (
                  <Button
                    variant="ghost"
                    key={c.id}
                    className={styles.conversation}
                    aria-current={c.id === selected ? "true" : undefined}
                    onClick={() => {
                      setSelected(c.id);
                      setInfo(false);
                      setConversations((all) =>
                        all.map((item) => (item.id === c.id ? { ...item, unread_count: 0 } : item)),
                      );
                    }}
                  >
                    <Avatar
                      name={title}
                      online={
                        c.kind !== "group" && presenceReady && other ? online[other.id] : undefined
                      }
                    />
                    <span>
                      <strong>{title}</strong>
                      <small>{c.last_message?.body || "Say hello"}</small>
                    </span>
                    <span className={styles.meta}>
                      <time>{time(c.last_message?.created_at ?? null)}</time>
                      {c.unread_count > 0 && <b>{c.unread_count}</b>}
                      {c.kind === "group" && <Users size={13} />}
                    </span>
                  </Button>
                );
              })}
          </div>
          <footer>
            <Avatar name={user.username} />
            <span>
              @{user.username}
              <small>{presenceReady ? "You’re online" : "Connecting to presence…"}</small>
            </span>
          </footer>
        </aside>
        {current ? (
          <Thread
            key={current.id}
            conversation={current}
            ownId={ownId}
            online={presenceReady ? online : {}}
            onBack={() => setSelected(null)}
            onInfo={() => setInfo(!info)}
            showInfo={info}
            onMessage={received}
          />
        ) : (
          <section className={styles.empty}>
            <div>
              <MessageCircle size={42} />
            </div>
            <p className={styles.eyebrow}>GOOD STORIES BRING US TOGETHER</p>
            <h2>Start a conversation.</h2>
            <p>
              Share a recommendation, catch up with a friend,
              <br />
              or bring your film club together.
            </p>
            <Button variant="ghost" className={styles.primary} onClick={() => setCreating(true)}>
              New message <Plus size={16} />
            </Button>
          </section>
        )}
      </div>
      {creating && (
        <NewConversation ownId={ownId} onClose={() => setCreating(false)} onCreated={created} />
      )}
    </main>
  );
}

function Thread({
  conversation,
  ownId,
  online,
  onBack,
  onInfo,
  showInfo,
  onMessage,
}: {
  conversation: Conversation;
  ownId: string;
  online: Record<string, boolean>;
  onBack: () => void;
  onInfo: () => void;
  showInfo: boolean;
  onMessage: (message: Message) => void;
}) {
  const [messages, setMessages] = useState<Message[]>([]),
    [state, setState] = useState<ConnectionState>("connecting"),
    [error, setError] = useState(""),
    [draft, setDraft] = useState(""),
    [loading, setLoading] = useState(true),
    [hasMore, setHasMore] = useState(false),
    [retry, setRetry] = useState(0);
  const [pending, setPending] = useState<{ id: string; body: string; failed: boolean } | null>(
    null,
  );
  const [profile, setProfile] = useState<PublicProfile | null>(null);
  const socket = useRef<ReturnType<typeof connectMessagingSocket> | null>(null),
    offset = useRef(0),
    onMessageRef = useRef(onMessage);
  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);
  const peer = conversation.members.find((m) => m.id !== ownId),
    title = conversationName(conversation, ownId),
    group = conversation.kind === "group";
  useEffect(() => {
    let live = true;
    if (peer && !group)
      void usersApi
        .public(peer.username)
        .then((p) => {
          if (live) setProfile(p);
        })
        .catch(() => {});
    return () => {
      live = false;
    };
  }, [peer, group]);
  useEffect(() => {
    const controller = new AbortController();
    async function history() {
      try {
        const data = await messagingApi.history(conversation.id, 0, controller.signal);
        if (!controller.signal.aborted) {
          setMessages((current) => mergeMessages(current, data.results));
          offset.current = Math.max(offset.current, data.results.length);
          setHasMore(data.count > offset.current);
        }
      } catch (e) {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : "Couldn’t load messages.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    socket.current = connectMessagingSocket(
      `/ws/chat/${conversation.id}/`,
      (frame) => {
        if (frame.type === "message" && frame.message && typeof frame.message === "object") {
          const message = frame.message as Message;
          if (
            typeof message.id !== "number" ||
            typeof message.body !== "string" ||
            message.conversation !== conversation.id
          )
            return;
          setMessages((current) => mergeMessages(current, [message]));
          setPending((p) => (p?.id === frame.client_msg_id ? null : p));
          onMessageRef.current(message);
          if (message.sender !== ownId && document.visibilityState === "visible") void history();
        }
        if (frame.type === "error") {
          setError(
            frame.code === "blocked"
              ? "This member is unavailable for messaging."
              : "Your message couldn’t be sent. Check the text and try again.",
          );
          setPending((p) => (p ? { ...p, failed: true } : null));
        }
      },
      (s) => {
        setState(s);
        if (s !== "connected") setPending((p) => (p ? { ...p, failed: true } : null));
      },
      () => {
        setError("");
        void history();
      },
    );
    void history();
    return () => {
      controller.abort();
      socket.current?.close();
    };
  }, [conversation.id, retry, ownId]);
  useEffect(() => {
    if (!pending || pending.failed) return;
    const timer = setTimeout(() => setPending((p) => (p ? { ...p, failed: true } : null)), 15000);
    return () => clearTimeout(timer);
  }, [pending]);
  async function older() {
    setLoading(true);
    try {
      const data = await messagingApi.history(conversation.id, offset.current);
      setMessages((current) => mergeMessages(current, data.results));
      offset.current += data.results.length;
      setHasMore(data.count > offset.current);
    } catch {
      setError("Older messages couldn’t load. Please try again.");
    } finally {
      setLoading(false);
    }
  }
  function send(event: FormEvent) {
    event.preventDefault();
    const body = draft.trim();
    if (!body || pending || state !== "connected") return;
    const id = crypto.randomUUID();
    if (socket.current?.send({ action: "send", body, client_msg_id: id })) {
      setPending({ id, body, failed: false });
      setDraft("");
      setError("");
    }
  }
  const presence =
    peer && online[peer.id] !== undefined
      ? online[peer.id]
        ? "Online now"
        : "Offline"
      : "Status unavailable";
  return (
    <>
      <section className={styles.thread}>
        <header>
          <Button
            variant="ghost"
            className={`${styles.icon} ${styles.back}`}
            aria-label="Back to conversations"
            onClick={onBack}
          >
            <ChevronLeft />
          </Button>
          <Avatar
            name={title}
            src={profile ? avatarUrl(profile.avatar) : undefined}
            online={!group && peer ? online[peer.id] : undefined}
          />
          <div>
            <h2>{title}</h2>
            <p>{group ? `${conversation.members.length} members` : presence}</p>
          </div>
          <Button
            variant="ghost"
            className={styles.icon}
            onClick={onInfo}
            aria-label="Conversation details"
            aria-expanded={showInfo}
          >
            <Info size={20} />
          </Button>
        </header>
        <div className={styles.connection} role="status">
          {state === "connected"
            ? "Connected · messages arrive live"
            : state === "closed"
              ? "Connection unavailable"
              : "Connecting to conversation…"}
          {state === "closed" && (
            <Button variant="ghost" onClick={() => setRetry((n) => n + 1)}>
              Reconnect
            </Button>
          )}
        </div>
        <AiMessages
          className={styles.feed}
          aria-label="Messages"
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          aria-busy={loading}
        >
          {hasMore && (
            <Button
              variant="ghost"
              className={styles.older}
              disabled={loading}
              onClick={() => void older()}
            >
              Load older messages
            </Button>
          )}
          {loading && (
            <p className={styles.notice} role="status">
              Loading messages…
            </p>
          )}
          {!loading && !messages.length && (
            <p className={styles.notice}>This is the beginning of your conversation. Say hello!</p>
          )}
          {messages.map((message, index) => {
            const own = message.sender === ownId;
            const date = message.created_at?.slice(0, 10);
            return (
              <div key={message.id}>
                {date && date !== messages[index - 1]?.created_at?.slice(0, 10) && (
                  <p className={styles.date}>
                    {new Date(message.created_at!).toLocaleDateString([], {
                      month: "long",
                      day: "numeric",
                      year: "numeric",
                    })}
                  </p>
                )}
                <article className={styles.message} data-own={own}>
                  {!own && <Avatar name={message.sender_username ?? "Member"} />}
                  <div>
                    {group && !own && <small>{message.sender_username ?? "Former member"}</small>}
                    <p>{message.body}</p>
                    <time>
                      {time(message.created_at)}
                      {own && <Check size={12} aria-label="Sent" />}
                    </time>
                  </div>
                </article>
              </div>
            );
          })}
          {pending && (
            <article className={styles.message} data-own="true">
              <div>
                <p>{pending.body}</p>
                <small>
                  {pending.failed
                    ? "Delivery not confirmed. Check the conversation before resending."
                    : "Sending…"}
                </small>
                {pending.failed && (
                  <Button
                    variant="ghost"
                    onClick={() => {
                      setDraft(pending.body);
                      setPending(null);
                    }}
                  >
                    Return text to composer
                  </Button>
                )}
              </div>
            </article>
          )}
        </AiMessages>
        {error && (
          <FeedbackAlert tone="error">
            {error}
            <Button variant="ghost" onClick={() => setRetry((n) => n + 1)}>
              Retry connection
            </Button>
          </FeedbackAlert>
        )}
        <form className={styles.composer} onSubmit={send}>
          <label className="sr-only" htmlFor="direct-message">
            Message {title}
          </label>
          <Textarea
            id="direct-message"
            placeholder={`Message ${title}…`}
            value={draft}
            maxLength={2000}
            rows={2}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
          />
          <div>
            <span>{draft.length}/2000 · Shift + Enter for a new line</span>
            <Button
              variant="ghost"
              type="submit"
              aria-label="Send message"
              disabled={state !== "connected" || !draft.trim() || !!pending}
            >
              <Send size={19} />
            </Button>
          </div>
        </form>
      </section>
      <aside className={styles.details} data-open={showInfo}>
        <Button
          variant="ghost"
          className={`${styles.icon} ${styles.detailsClose}`}
          aria-label="Close details"
          onClick={onInfo}
        >
          <X />
        </Button>
        <p className={styles.eyebrow}>{group ? "GROUP INFO" : "PROFILE INFO"}</p>
        <Avatar name={title} large src={profile ? avatarUrl(profile.avatar) : undefined} />
        <h2>{profile?.display_name || title}</h2>
        <p>{group ? `${conversation.members.length} members` : presence}</p>
        {profile?.bio && <p className={styles.bio}>{profile.bio}</p>}
        {!group && peer && (
          <Link className={styles.profileLink} href={`/users/${encodeURIComponent(peer.username)}`}>
            View profile <ArrowUpRight size={14} />
          </Link>
        )}
        <div className={styles.members}>
          <h3>{group ? "Members" : "In this conversation"}</h3>
          {conversation.members.map((member: Member) => (
            <Link key={member.id} href={`/users/${encodeURIComponent(member.username)}`}>
              <Avatar name={member.username} online={online[member.id]} />
              <span>
                {member.username}
                {member.id === ownId && <small>You</small>}
              </span>
            </Link>
          ))}
        </div>
        <p className={styles.detailsNote}>Good films. Better conversations.</p>
      </aside>
    </>
  );
}
