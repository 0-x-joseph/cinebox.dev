"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { useState } from "react";
import Link from "@/components/ui/app-link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { normalizeChatMarkdown, remarkTitleReferences } from "@/lib/chat-markdown";
import { ArrowUpRight, Check, Copy } from "lucide-react";
import type { ChatSource } from "@/lib/chat-api";
import MoviePoster from "./chat/movie-poster";
import styles from "./chat/response.module.css";

/** Renders incoming text immediately; animation never delays or replays the stream. */
export default function StreamingText({
  content,
  sources = [],
  streaming = false,
}: {
  content: string;
  sources?: ChatSource[];
  streaming?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const titles = new Map(
    sources.map((source) => [`${source.content_type}:${source.tmdb_id}`, source]),
  );
  for (const match of content.matchAll(/\*\*([^*]+)\*\*\s*\(`?((movie|tv):(\d+))`?\)/g)) {
    const id = Number(match[4]);
    if (Number.isSafeInteger(id) && id > 0 && !titles.has(match[2]))
      titles.set(match[2], {
        title: match[1],
        content_type: match[3] as "movie" | "tv",
        tmdb_id: id,
      });
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setCopyError(false);
    } catch {
      setCopyError(true);
    }
  }
  return (
    <div className={styles.response}>
      <div className={styles.prose}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkTitleReferences]}
          skipHtml
          components={{
            table: ({ children }) => (
              <div
                className={styles.tableWrap}
                role="region"
                aria-label="Response table"
                tabIndex={0}
              >
                <table>{children}</table>
              </div>
            ),
            a: ({ href, children }) => {
              const reference = /^\/media\/(movie|tv)\/(\d+)$/.exec(href ?? "");
              if (reference)
                return (
                  <Link className={styles.citation} href={href!}>
                    {titles.get(`${reference[1]}:${reference[2]}`)?.title ?? children}
                    <ArrowUpRight size={11} aria-hidden />
                  </Link>
                );
              return href ? (
                <a href={href} target="_blank" rel="noopener noreferrer">
                  {children}
                </a>
              ) : (
                <span>{children}</span>
              );
            },
            img: ({ alt }) => <span>{alt}</span>,
          }}
        >
          {normalizeChatMarkdown(content)}
        </ReactMarkdown>
        {streaming && <span aria-hidden className={styles.cursor} />}
      </div>
      {!!titles.size && (
        <div className={styles.recommendations} aria-label="Recommended titles">
          {Array.from(titles.values()).map((source) => (
            <Link
              className={styles.card}
              key={`${source.content_type}:${source.tmdb_id}`}
              href={`/media/${source.content_type}/${source.tmdb_id}`}
              aria-label={source.title}
            >
              <MoviePoster type={source.content_type} id={source.tmdb_id} title={source.title} />
              <span className={styles.cardText}>
                <small>{source.content_type === "movie" ? "FILM" : "TV SERIES"}</small>
                <strong>{source.title}</strong>
                <span>Explore on CineBox</span>
              </span>
              <ArrowUpRight size={16} aria-hidden />
            </Link>
          ))}
        </div>
      )}
      {!streaming && content && (
        <div className={styles.actions}>
          <button type="button" onClick={copy} aria-label="Copy response">
            {copied ? <Check size={14} /> : <Copy size={14} />}
            {copied ? "Copied" : "Copy response"}
          </button>
          {copyError && (
            <FeedbackAlert>Couldn’t copy. Select the text to copy it manually.</FeedbackAlert>
          )}
        </div>
      )}
    </div>
  );
}
