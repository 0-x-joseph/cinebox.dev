"use client"

import { FeedbackAlert } from "@/components/ui/feedback-alert"
import { useState, type ReactNode } from "react"
import Link from "next/link"
import { ArrowUpRight, Check, Copy } from "lucide-react"
import type { ChatSource } from "@/lib/chat-api"
import MoviePoster from "./chat/movie-poster"
import styles from "./chat/response.module.css"

/** Renders incoming text immediately; animation never delays or replays the stream. */
export default function StreamingText({ content, sources = [], streaming = false }: { content: string; sources?: ChatSource[]; streaming?: boolean }) {
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState(false)
  const titles = new Map(sources.map(source => [`${source.content_type}:${source.tmdb_id}`, source]))
  for (const match of content.matchAll(/\*\*([^*]+)\*\*\s*\(`?((movie|tv):(\d+))`?\)/g)) {
    const id = Number(match[4])
    if (Number.isSafeInteger(id) && id > 0 && !titles.has(match[2])) titles.set(match[2], { title: match[1], content_type: match[3] as "movie" | "tv", tmdb_id: id })
  }
  function inline(text: string, prefix: string): ReactNode[] {
    return text.split(/(\*\*[^*]+\*\*|`?(?:movie|tv):\d+`?)/g).flatMap((part, index) => {
      const key = `${prefix}-${index}`
      const reference = /^`?((movie|tv):(\d+))`?$/.exec(part)
      if (reference && Number.isSafeInteger(Number(reference[3])) && Number(reference[3]) > 0) {
        return [<Link key={key} className={styles.citation} href={`/media/${reference[2]}/${reference[3]}`}>{titles.get(reference[1])?.title ?? "View title"}<ArrowUpRight size={11} aria-hidden /></Link>]
      }
      if (part.startsWith("**") && part.endsWith("**")) return [<strong key={key}>{part.slice(2, -2)}</strong>]
      return part.split(/(\s+)/).map((word, i) => <span key={`${key}-${i}`} className={streaming && word.trim() ? styles.word : undefined}>{word}</span>)
    })
  }
  const blocks: ReactNode[] = []
  const lines = content.split("\n")
  for (let i = 0; i < lines.length; i++) {
    if (!lines[i].trim()) continue
    const list = /^\s*(?:[-*]|\d+[.)])\s+/.exec(lines[i])
    if (list) {
      const start = i, items: ReactNode[] = [], ordered = /^\s*\d/.test(lines[i])
      const marker = ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*]\s+/
      while (i < lines.length && marker.test(lines[i])) {
        items.push(<li key={i}>{inline(lines[i].replace(marker, ""), String(i))}</li>); i++
        // Blank lines between recommendations do not start a new list.
        let next = i
        while (next < lines.length && !lines[next].trim()) next++
        if (next < lines.length && marker.test(lines[next])) i = next
      }
      i--
      blocks.push(ordered ? <ol key={start}>{items}</ol> : <ul key={start}>{items}</ul>)
    } else if (/^#{1,6}\s/.test(lines[i])) blocks.push(<h3 key={i}>{inline(lines[i].replace(/^#{1,6}\s+/, ""), String(i))}</h3>)
    else blocks.push(<p key={i}>{inline(lines[i], String(i))}</p>)
  }
  async function copy() {
    try { await navigator.clipboard.writeText(content); setCopied(true); setCopyError(false) }
    catch { setCopyError(true) }
  }
  return <div className={styles.response}>
    <div className={styles.prose}>{blocks}{streaming && <span aria-hidden className={styles.cursor} />}</div>
    {!!titles.size && <div className={styles.recommendations} aria-label="Recommended titles">{Array.from(titles.values()).map(source => <Link className={styles.card} key={`${source.content_type}:${source.tmdb_id}`} href={`/media/${source.content_type}/${source.tmdb_id}`} aria-label={source.title}>
      <MoviePoster type={source.content_type} id={source.tmdb_id} title={source.title} /><span className={styles.cardText}><small>{source.content_type === "movie" ? "FILM" : "TV SERIES"}</small><strong>{source.title}</strong><span>Explore on CineBox</span></span><ArrowUpRight size={16} aria-hidden />
    </Link>)}</div>}
    {!streaming && content && <div className={styles.actions}><button type="button" onClick={copy} aria-label="Copy response">{copied ? <Check size={14} /> : <Copy size={14} />}{copied ? "Copied" : "Copy response"}</button>{copyError && <FeedbackAlert>Couldn’t copy. Select the text to copy it manually.</FeedbackAlert>}</div>}
  </div>
}
