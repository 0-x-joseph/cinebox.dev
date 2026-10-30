"use client";

import { useEffect, useRef, useState, type ComponentProps } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

export function replayErrorShake(element: HTMLElement | null) {
  if (!element) return;
  element.classList.remove("is-shaking");
  void element.offsetWidth;
  element.classList.add("is-shaking");
}

export function AuthField({
  label,
  error,
  attempt,
  hint,
  ...props
}: ComponentProps<typeof Input> & {
  label: string;
  error?: string;
  attempt: number;
  hint?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [visible, setVisible] = useState(false);
  const isPassword = props.type === "password";

  useEffect(() => {
    if (error) replayErrorShake(input.current);
  }, [error, attempt]);

  return (
    <div className={`t-input-wrap grid gap-2 ${error ? "is-error" : ""}`}>
      <label htmlFor={props.id} className="text-sm font-medium text-white/80">
        {label}
      </label>
      <div className="relative">
        <Input
          {...props}
          ref={input}
          type={isPassword && visible ? "text" : props.type}
          aria-invalid={!!error}
          aria-describedby={error ? `${props.id}-error` : hint ? `${props.id}-hint` : undefined}
          className={`t-input h-12 rounded-xl border-white/15 bg-white/[0.04] text-white placeholder:text-white/30 focus-visible:border-[#45f0d0] focus-visible:ring-[#45f0d0]/15 ${isPassword ? "pr-12" : ""} ${error ? "is-error !border-rose-400" : ""}`}
          onAnimationEnd={() => input.current?.classList.remove("is-shaking")}
        />
        {isPassword && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            disabled={props.disabled}
            className="absolute right-2 top-2 text-white/50 hover:bg-white/10 hover:text-white"
            aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
            aria-pressed={visible}
            onClick={() => setVisible(!visible)}
          >
            {visible ? <EyeOff /> : <Eye />}
          </Button>
        )}
      </div>
      {hint && !error && (
        <p id={`${props.id}-hint`} className="text-xs leading-5 text-white/45">
          {hint}
        </p>
      )}
      <p
        id={`${props.id}-error`}
        className={`t-error-msg text-xs leading-5 text-rose-300 ${error ? "" : "hidden"}`}
      >
        {error}
      </p>
    </div>
  );
}
