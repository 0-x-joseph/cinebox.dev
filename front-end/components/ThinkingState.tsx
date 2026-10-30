"use client";

import { useEffect, useId, useState } from "react";
import { Check, ChevronDown, LoaderCircle, Sparkles } from "lucide-react";
import styles from "./chat/response.module.css";

/** Beautiful UI's expandable trace pattern, driven by real chat events instead of demo timers.
 * Reference: https://www.beautifului.dev/r/thinking-state.json
 */
export default function ThinkingState({
  sourceCount = 0,
  responding = false,
  complete = false,
}: {
  sourceCount?: number;
  responding?: boolean;
  complete?: boolean;
}) {
  const [manualExpanded, setExpanded] = useState<boolean | null>(null);
  const [revealed, setRevealed] = useState(false);
  const id = useId();
  useEffect(() => {
    const timer = setTimeout(() => setRevealed(true), 600);
    return () => clearTimeout(timer);
  }, []);
  const expanded = manualExpanded ?? (revealed && !responding && !complete);
  const rows = [
    { label: "Request sent", done: true },
    ...(sourceCount ? [{ label: `${sourceCount} recommended titles received`, done: true }] : []),
    {
      label: complete
        ? "Reply received"
        : responding
          ? "Writing your reply"
          : "Waiting for the AI response",
      done: complete,
    },
  ];
  return (
    <div className={styles.thinking}>
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={id}
        onClick={() => setExpanded(!expanded)}
      >
        <Sparkles size={15} aria-hidden />
        <span className={!responding && !complete ? styles.shimmer : undefined}>
          {complete ? "Response ready" : responding ? "Responding" : "Thinking"}
        </span>
        <ChevronDown
          size={14}
          aria-hidden
          style={{ transform: expanded ? "rotate(180deg)" : undefined }}
        />
      </button>
      <div
        id={id}
        className={styles.traceGrid}
        inert={!expanded}
        style={{ gridTemplateRows: expanded ? "1fr" : "0fr", opacity: expanded ? 1 : 0 }}
      >
        <div className={styles.traceClip}>
          <div className={styles.trace}>
            {rows.map((row, index) => (
              <div
                className={styles.traceRow}
                key={index}
                style={{ animationDelay: `${index * 120}ms` }}
              >
                {row.done ? (
                  <Check size={13} aria-hidden />
                ) : (
                  <LoaderCircle size={13} className={styles.spinner} aria-hidden />
                )}
                <span>{row.label}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
