"use client";

import * as React from "react";
import { ArrowDown } from "lucide-react";
import { cn } from "@/lib/utils";

interface AiMessagesProps extends React.HTMLAttributes<HTMLDivElement> {
  autoScroll?: boolean;
}

/** Scrollable message container adapted from the supplied AiMessages component. */
function AiMessages({ children, className, autoScroll = true, ...props }: AiMessagesProps) {
  const containerRef = React.useRef<HTMLDivElement>(null);
  const atBottom = React.useRef(true);
  const [isAtBottom, setIsAtBottom] = React.useState(true);
  const scrollToBottom = React.useCallback((behavior: ScrollBehavior = "smooth") => {
    const container = containerRef.current;
    if (!container) return;
    container.scrollTo({
      top: container.scrollHeight,
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : behavior,
    });
  }, []);
  React.useLayoutEffect(() => {
    if (autoScroll && atBottom.current) scrollToBottom("instant");
  }, [children, autoScroll, scrollToBottom]);

  return (
    <div data-slot="ai-messages" className={cn("relative min-h-0 flex-1", className)} {...props}>
      <div
        ref={containerRef}
        className="absolute inset-0 touch-pan-y overflow-y-auto"
        onScroll={(event) => {
          const { scrollTop, scrollHeight, clientHeight } = event.currentTarget;
          const bottom = scrollHeight - scrollTop - clientHeight < 100;
          atBottom.current = bottom;
          setIsAtBottom(bottom);
        }}
      >
        <div className="mx-auto flex min-w-0 max-w-3xl flex-col px-4 py-6 sm:px-6">
          {children}
          <div className="min-h-6 shrink-0" />
        </div>
      </div>
      {!isAtBottom && (
        <button
          type="button"
          onClick={() => scrollToBottom()}
          aria-label="Scroll to bottom"
          className="absolute bottom-4 left-1/2 z-10 flex size-9 -translate-x-1/2 items-center justify-center rounded-full border border-border bg-background text-foreground shadow-lg transition-colors hover:bg-muted"
        >
          <ArrowDown className="size-4" />
        </button>
      )}
    </div>
  );
}
export { AiMessages };
export type { AiMessagesProps };
export default AiMessages;
