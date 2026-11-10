"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { useRef, useState, type FormEvent } from "react";
import { authApi, AuthApiError } from "@/lib/auth-api";
import { changePasswordFormSchema, zodFieldErrors } from "@/lib/form-validation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function ChangePassword() {
  const [fields, setFields] = useState({ old_password: "", new_password1: "", new_password2: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (lock.current) return;
    setErrors({});
    setMessage("");
    const validation = changePasswordFormSchema.safeParse(fields);
    if (!validation.success) {
      setErrors(zodFieldErrors(validation.error));
      return;
    }
    lock.current = true;
    setBusy(true);
    try {
      await authApi.changePassword(
        validation.data.old_password,
        validation.data.new_password1,
        validation.data.new_password2,
      );
      setFields({ old_password: "", new_password1: "", new_password2: "" });
      setMessage("Your password has been changed.");
    } catch (error) {
      setErrors(
        error instanceof AuthApiError
          ? { ...error.fieldErrors, form: error.message }
          : { form: "Couldn’t change your password. Please try again." },
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <section
      className="mt-8 rounded-xl border border-white/10 p-5"
      aria-labelledby="change-password-title"
    >
      <h3 id="change-password-title" className="text-lg font-semibold">
        Change password
      </h3>
      <form noValidate onSubmit={submit} className="mt-4 grid max-w-lg gap-4">
        {(
          [
            ["old_password", "Current password"],
            ["new_password1", "New password"],
            ["new_password2", "Confirm new password"],
          ] as const
        ).map(([key, label]) => (
          <div key={key}>
            <label htmlFor={key} className="mb-2 block text-sm">
              {label}
            </label>
            <Input
              id={key}
              type="password"
              autoComplete={key === "old_password" ? "current-password" : "new-password"}
              required
              maxLength={128}
              disabled={busy}
              value={fields[key]}
              onChange={(event) => {
                setFields({ ...fields, [key]: event.target.value });
                setErrors({});
              }}
              aria-invalid={!!errors[key]}
              aria-describedby={errors[key] ? `${key}-error` : undefined}
            />
            {errors[key] && (
              <p id={`${key}-error`} className="mt-1 text-sm text-red-300">
                {errors[key]}
              </p>
            )}
          </div>
        ))}
        {errors.form && <FeedbackAlert tone="error">{errors.form}</FeedbackAlert>}
        <Button type="submit" disabled={busy}>
          {busy ? "Changing password…" : "Change password"}
        </Button>
        <p role="status" className="text-sm text-[#45f0d0]">
          {message}
        </p>
      </form>
    </section>
  );
}
