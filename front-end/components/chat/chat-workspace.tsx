"use client"

import Link from "next/link"
import { useEffect, useRef, useState, type FormEvent } from "react"
import { ArrowLeft, ArrowUp, Bot, Film, Maximize2, MessageCircle, Plus, Sparkles, Square, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import styles from "./chat.module.css"

import type { ChatMessage, ChatConversation } from "@/lib/chat-api"
export interface ChatWorkspaceProps {
  expanded?: boolean
  conversations: ChatConversation[]
  active: ChatConversation | null
  busy: boolean
  historyNotice?: string
  historyLoading?: boolean
  onRefreshHistory?: () => void
  error: string
  signedIn: boolean
  draft: string
  setDraft: (value: string) => void
  onSend: (text: string) => void
  onStop: () => void
  onNew: () => void
  onSelect: (id: string) => void
  onClose?: () => void
}

const emptyMessages: ChatMessage[] = []
const suggestions = ["Find me a film for tonight", "A series worth getting hooked on", "Something like my favorite movie"]

export function ChatWorkspace({ expanded = false, conversations, active, busy, error, historyNotice, historyLoading, onRefreshHistory, signedIn, draft, setDraft, onSend, onStop, onNew, onSelect, onClose }: ChatWorkspaceProps) {
  const messages = active?.messages ?? emptyMessages
  const feed = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const input = useRef<HTMLTextAreaElement>(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  useEffect(() => {
    if (follow.current) feed.current?.scrollTo({ top: feed.current.scrollHeight })
  }, [messages, busy])
  useEffect(() => { follow.current = true; feed.current?.scrollTo({ top: feed.current.scrollHeight }) }, [active?.id])
  function submit(event: FormEvent) {
    event.preventDefault()
    if (!draft.trim() || busy || !signedIn) return
    follow.current = true
    onSend(draft.trim())
  }
  return <div className={`${styles.workspace} ${expanded ? styles.expanded : styles.compact}`}>
    {expanded && <aside className={styles.sidebar} data-open={historyOpen}>
      <Link href="/home" className={styles.brand}>CineBox<span> / AI</span></Link>
      <Button onClick={() => { onNew(); setHistoryOpen(false); input.current?.focus() }} disabled={busy} className={styles.newChat}><Plus />New conversation</Button>
      <p className={styles.label}>YOUR CONVERSATIONS</p>
      {historyLoading && <p role="status" className={styles.historyNotice}>Loading history…</p>}
      {historyNotice && <p className={styles.historyNotice}>{historyNotice}<button onClick={onRefreshHistory} disabled={busy || historyLoading}>Retry history</button></p>}
      <nav aria-label="Chat history" className={styles.history}>
        {conversations.length === 0 && <p>Your conversations will appear here.</p>}
        {conversations.map((conversation) => <button key={conversation.id} disabled={busy} aria-current={conversation.id === active?.id ? "page" : undefined} onClick={() => { onSelect(conversation.id); setHistoryOpen(false) }}><MessageCircle size={15} /><span>{conversation.title}</span></button>)}
      </nav>
      <Link href="/home" className={styles.back}><ArrowLeft size={16} />Back to CineBox</Link>
    </aside>}
    <section className={styles.chat} aria-label="CineBox AI chat">
      <header className={styles.header}>
        <div className={styles.identity}><span className={styles.botIcon}><Sparkles size={17} /></span><div><strong>CineBox AI</strong><p>Your movie companion</p></div></div>
        <div className={styles.controls}>
          {expanded && <Button variant="ghost" className={styles.mobileHistory} aria-expanded={historyOpen} aria-label="Toggle conversation history" onClick={() => setHistoryOpen(!historyOpen)}><MessageCircle /></Button>}
          {!expanded && <><Button variant="ghost" size="icon" aria-label="New conversation" disabled={busy} onClick={onNew}><Plus /></Button><Link href="/chat" aria-label="Expand chat" className={styles.iconButton}><Maximize2 size={16} /></Link><Button variant="ghost" size="icon" aria-label="Close chat" onClick={onClose}><X /></Button></>}
          {expanded && <Link href="/home" aria-label="Back to home" className={styles.iconButton}><X size={17} /></Link>}
        </div>
      </header>
      <div ref={feed} className={styles.feed} onScroll={(event) => { const el = event.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80 }}>
        {messages.length === 0 ? <div className={styles.welcome}>
          <div className={styles.orb}><Sparkles size={32} /></div><p className={styles.label}>A LITTLE GUIDANCE. A GREAT NEXT WATCH.</p><h1>What are you<br />in the mood for?</h1><p>Find your next favorite film, explore a new series,<br className={styles.desktopBreak} /> or talk about the stories you love.</p>
          <div className={styles.suggestions}>{suggestions.map((text) => <button key={text} onClick={() => { setDraft(text); input.current?.focus() }}><Film size={16} /><span>{text}</span><ArrowUp size={14} /></button>)}</div>
        </div> : <div className={styles.messages} aria-label="Conversation messages">{messages.map((message) => <article key={message.id} className={styles.message} data-role={message.role}><span className={styles.messageAuthor}>{message.role === "user" ? "You" : <><Sparkles size={13} />CineBox AI</>}</span><div>{message.content || (busy ? "Thinking…" : message.status === "stopped" ? "Response stopped." : "No response received.")}</div>{message.status && message.content && <p className={styles.messageNote}>{message.status === "stopped" ? "Response stopped." : "Response incomplete."}</p>}{!!message.sources?.length && <div className={styles.sources} aria-label="Source titles">{message.sources.map((source) => <Link key={`${source.content_type}-${source.tmdb_id}`} href={`/media/${source.content_type}/${source.tmdb_id}`}><Film size={13} />{source.title}</Link>)}</div>}</article>)}</div>}
      </div>
      <div className={styles.composerWrap}>
        {error && <p role="alert" className={styles.error}>{error}</p>}
        {!signedIn ? <div className={styles.signIn}><p>Sign in to talk with your movie companion.</p><Link href="/login?next=%2Fchat">Sign in to chat <ArrowUp size={15} /></Link></div> : <form className={styles.composer} onSubmit={submit}>
          <label className="sr-only" htmlFor={expanded ? "chat-full-input" : "chat-widget-input"}>Message CineBox AI</label>
          <textarea ref={input} id={expanded ? "chat-full-input" : "chat-widget-input"} placeholder="Ask about a film, a mood, a story…" value={draft} maxLength={10000} rows={2} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} />
          <div className={styles.composerBottom}><span><Sparkles size={13} />Made for your next watch</span>{busy ? <Button type="button" onClick={onStop} className={styles.send} aria-label="Stop response"><Square size={15} /></Button> : <Button type="submit" disabled={!draft.trim()} className={styles.send} aria-label="Send message"><ArrowUp size={18} /></Button>}</div>
        </form>}
        <p className={styles.disclaimer}>AI can make mistakes. Check important details.</p>
        <span className="sr-only" role="status">{busy ? "CineBox AI is responding." : messages.length ? "Response complete." : "Ready to chat."}</span>
      </div>
    </section>
  </div>
}

export function ChatLauncher({ open, onClick }: { open: boolean; onClick: () => void }) {
  return <button className={styles.launcher} onClick={onClick} aria-label={open ? "Close CineBox AI" : "Open CineBox AI"} aria-expanded={open} aria-controls="cinebox-chat-widget">{open ? <X size={22} /> : <Bot size={25} />}<span>Ask CineBox</span></button>
}
