"use client";

import {
  Children,
  isValidElement,
  useEffect,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { cn } from "@/lib/utils";

// Compare message text, not element identity: unrelated renders must not restart the timer.
function messageText(node: ReactNode): string {
  return Children.toArray(node)
    .map((child) =>
      isValidElement<{ children?: ReactNode }>(child)
        ? messageText(child.props.children)
        : String(child),
    )
    .join("");
}

export function FeedbackAlert({
  tone = "error",
  title,
  children,
  className,
  ...props
}: Omit<ComponentProps<"div">, "title"> & {
  tone?: "error" | "success" | "info";
  title?: ReactNode;
}) {
  const [host, setHost] = useState<HTMLElement | null>(null);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const signature = children ? `${tone}:${messageText(title)}:${messageText(children)}` : "";
  const previous = useRef("");
  useEffect(() => {
    let region = document.getElementById("app-feedback");
    if (!region) {
      region = document.createElement("div");
      region.id = "app-feedback";
      region.className =
        "fixed top-4 right-4 z-[9999] flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-3 pointer-events-none";
      region.setAttribute("aria-label", "Notifications");
      document.body.appendChild(region);
    }
    // The portal host is only available after hydration.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setHost(region);
  }, []);
  useEffect(() => {
    if (previous.current !== signature) {
      previous.current = signature;
      setDismissed(null);
    }
    if (!signature) return;
    const timer = window.setTimeout(() => setDismissed(signature), 3000);
    return () => window.clearTimeout(timer);
  }, [signature]);
  if (!host || !signature || dismissed === signature) return null;
  const Icon = tone === "error" ? CircleAlert : tone === "success" ? CircleCheck : Info;
  return createPortal(
    <Alert
      {...props}
      variant={tone === "error" ? "destructive" : "default"}
      role={tone === "error" ? "alert" : "status"}
      className={cn(
        className,
        "pointer-events-auto relative !m-0 !w-full min-w-0 !max-w-none bg-background px-4 py-3 pr-10 leading-6 shadow-xl [overflow-wrap:anywhere]",
        tone === "error"
          ? "border-destructive/40"
          : tone === "success"
            ? "border-primary/40 text-primary"
            : "border-border",
      )}
    >
      <Icon aria-hidden="true" className="size-4" />
      <AlertTitle>
        {title ??
          (tone === "error"
            ? "Something went wrong"
            : tone === "success"
              ? "Success"
              : "Good to know")}
      </AlertTitle>
      <AlertDescription className="col-start-2 min-w-0 text-current/90 [&_button]:underline [&_button]:underline-offset-4 [&_button]:font-medium [&_button]:cursor-pointer [&_button]:min-h-10 [&_button]:mx-1">
        {children}
      </AlertDescription>
      <button
        type="button"
        aria-label="Dismiss notification"
        onClick={() => setDismissed(signature)}
        className="absolute right-1 top-1 grid size-8 place-items-center rounded-md hover:bg-muted"
      >
        <X className="size-4" />
      </button>
    </Alert>,
    host,
  );
}
