"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { Camera, Check, LoaderCircle, ShieldCheck } from "lucide-react";
import Image from "next/image";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { avatarUrl, ProfileError, usersApi, type UserProfile } from "@/lib/users-api";
import { profileUpdateSchema, zodFieldErrors } from "@/lib/form-validation";
import styles from "./profile.module.css";

const editable = [
  "display_name",
  "username",
  "first_name",
  "last_name",
  "bio",
  "timezone",
  "language",
  "is_private",
] as const;
const timezones = ["UTC", ...Intl.supportedValuesOf("timeZone")];

export function ProfileEditor({
  profile,
  onSaved,
}: {
  profile: UserProfile;
  onSaved: (profile: UserProfile) => void;
}) {
  const [draft, setDraft] = useState(profile);
  const [baseline, setBaseline] = useState(profile);
  const [removeAvatar, setRemoveAvatar] = useState(false);
  const [avatar, setAvatar] = useState<File | null>(null);
  const [preview, setPreview] = useState<string>();
  const previewRef = useRef<string | undefined>(undefined);
  const fileRef = useRef<HTMLInputElement>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const dirty = removeAvatar || !!avatar || editable.some((key) => draft[key] !== baseline[key]);

  useEffect(
    () => () => {
      if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    },
    [],
  );
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    const leave = (event: MouseEvent) => {
      const link = (event.target as Element).closest?.("a[href]") as HTMLAnchorElement | null;
      if (
        link &&
        link.target !== "_blank" &&
        link.pathname !== window.location.pathname &&
        !window.confirm("Discard your unsaved profile changes?")
      ) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    window.addEventListener("beforeunload", warn);
    document.addEventListener("click", leave, true);
    return () => {
      window.removeEventListener("beforeunload", warn);
      document.removeEventListener("click", leave, true);
    };
  }, [dirty]);

  function change(key: (typeof editable)[number], value: string | boolean) {
    setDraft((current) => ({ ...current, [key]: value }));
    setMessage("");
    setErrors((current) => ({ ...current, [key]: "" }));
  }

  function reset() {
    setDraft(baseline);
    setRemoveAvatar(false);
    setAvatar(null);
    setPreview(undefined);
    setMessage("");
    setErrors({});
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = undefined;
    if (fileRef.current) fileRef.current.value = "";
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!dirty || saving) return;
    setErrors({});
    setMessage("");
    const changes = Object.fromEntries(
      editable.filter((key) => draft[key] !== baseline[key]).map((key) => [key, draft[key]]),
    );
    const validation = profileUpdateSchema.safeParse(changes);
    if (!validation.success) {
      setErrors(zodFieldErrors(validation.error));
      return;
    }
    setSaving(true);
    const body = new FormData();
    for (const [key, value] of Object.entries(validation.data)) body.append(key, String(value));
    const savedDraft = { ...draft, ...validation.data };
    try {
      if ([...body.keys()].length) await usersApi.update(body);
      // The profile serializer no longer accepts avatar uploads.
      if (removeAvatar) {
        await usersApi.removeAvatar();
        savedDraft.avatar = null;
      } else if (avatar) {
        const uploaded = await usersApi.uploadAvatar(avatar);
        if (uploaded) savedDraft.avatar = uploaded.avatar;
      }
      setRemoveAvatar(false);
      setBaseline(savedDraft);
      setDraft(savedDraft);
      setAvatar(null);
      onSaved(savedDraft);
      setMessage("Your changes are saved.");
      try {
        const fresh = await usersApi.me();
        if (fresh) {
          setBaseline(fresh);
          setDraft(fresh);
          onSaved(fresh);
          if (previewRef.current) URL.revokeObjectURL(previewRef.current);
          previewRef.current = undefined;
          setPreview(undefined);
          if (fileRef.current) fileRef.current.value = "";
        }
      } catch {
        setMessage("Your changes are saved. Refresh later to see the latest profile.");
      }
    } catch (error) {
      setErrors(
        error instanceof ProfileError
          ? {
              ...error.fields,
              avatar: error.fields.file || error.fields.avatar || "",
              form: error.message,
            }
          : { form: "We couldn’t save your changes. Please try again." },
      );
    } finally {
      setSaving(false);
    }
  }

  const image = removeAvatar ? undefined : preview || avatarUrl(draft.avatar);

  return (
    <form noValidate onSubmit={save} className={styles.editor}>
      <div className={styles.sectionTitle} id="personal-info">
        <div>
          <p className={styles.eyebrow}>MAKE YOURSELF AT HOME</p>
          <h1>Personal information</h1>
        </div>
        <span role="status" className={styles.status}>
          {saving ? (
            <>
              <LoaderCircle size={16} className="animate-spin" /> Saving changes
            </>
          ) : message ? (
            <>
              <Check size={16} /> Saved
            </>
          ) : dirty ? (
            "Unsaved changes"
          ) : (
            <>
              <ShieldCheck size={16} /> Up to date
            </>
          )}
        </span>
      </div>
      <fieldset disabled={saving} className="min-w-0 border-0 p-0">
        <legend className="sr-only">Edit your profile</legend>
        <div className={styles.avatarRow}>
          <div className={styles.avatar}>
            <span>{(draft.display_name || draft.username).slice(0, 2).toUpperCase()}</span>
            {image && (
              <Image
                key={image}
                src={image}
                alt="Your profile photo"
                fill
                unoptimized
                sizes="112px"
                className="object-cover"
                onError={(event) => {
                  event.currentTarget.style.opacity = "0";
                }}
              />
            )}
            <button
              type="button"
              aria-label="Change profile photo"
              onClick={() => fileRef.current?.click()}
            >
              <Camera size={17} />
            </button>
          </div>
          <div>
            <h2>Your profile photo</h2>
            <p>A familiar face for your corner of CineBox.</p>
            <Button
              type="button"
              variant="outline"
              className="mt-3 h-9 rounded-full px-4"
              onClick={() => fileRef.current?.click()}
            >
              Upload photo
            </Button>
            {image && (
              <Button
                type="button"
                variant="ghost"
                className="mt-3 h-9 rounded-full px-4"
                onClick={() => {
                  setRemoveAvatar(!!baseline.avatar);
                  setAvatar(null);
                  setPreview(undefined);
                  if (previewRef.current) URL.revokeObjectURL(previewRef.current);
                  previewRef.current = undefined;
                  if (fileRef.current) fileRef.current.value = "";
                  setMessage("");
                  setErrors((current) => ({ ...current, avatar: "" }));
                }}
              >
                Remove photo
              </Button>
            )}
            <p className={styles.hint}>JPG, PNG or WebP. Up to 5 MB.</p>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="sr-only"
            tabIndex={-1}
            aria-label="Profile photo file"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              if (
                !["image/jpeg", "image/png", "image/webp"].includes(file.type) ||
                file.size > 5 * 1024 * 1024
              ) {
                setErrors((current) => ({
                  ...current,
                  avatar: "Choose a JPG, PNG or WebP image smaller than 5 MB.",
                }));
                return;
              }
              if (previewRef.current) URL.revokeObjectURL(previewRef.current);
              previewRef.current = URL.createObjectURL(file);
              setPreview(previewRef.current);
              setAvatar(file);
              setRemoveAvatar(false);
              setMessage("");
              setErrors((current) => ({ ...current, avatar: "" }));
            }}
          />
        </div>
        {errors.avatar && <FeedbackAlert tone="error">{errors.avatar}</FeedbackAlert>}
        <div className={styles.fields}>
          {(
            [
              ["display_name", "Display name", "Your name", 50],
              ["username", "Username", "Your username", 150],
            ] as const
          ).map(([key, label, placeholder, maxLength]) => (
            <label key={key} className={styles.field}>
              {label}
              <Input
                aria-label={label}
                name={key}
                type="text"
                autoComplete={key === "display_name" ? "nickname" : key}
                value={draft[key]}
                required={key !== "display_name"}
                maxLength={maxLength}
                placeholder={placeholder}
                onChange={(event) => change(key, event.target.value)}
                aria-invalid={!!errors[key]}
                aria-describedby={errors[key] ? `${key}-error` : undefined}
              />
              {errors[key] && (
                <span id={`${key}-error`} className={styles.error}>
                  {errors[key]}
                </span>
              )}
            </label>
          ))}
          <label className={styles.field}>
            Email address
            <Input aria-label="Email address" value={draft.email} readOnly />
            <span className={styles.hint}>Read-only on your account.</span>
          </label>

          {(
            [
              ["first_name", "First name", "given-name"],
              ["last_name", "Last name", "family-name"],
            ] as const
          ).map(([key, label, autoComplete]) => (
            <label key={key} className={styles.field}>
              {label}
              <Input
                name={key}
                autoComplete={autoComplete}
                value={draft[key] || ""}
                maxLength={150}
                placeholder="Not provided"
                onChange={(event) => change(key, event.target.value)}
                aria-invalid={!!errors[key]}
                aria-describedby={errors[key] ? `${key}-error` : undefined}
              />
              {errors[key] && (
                <span id={`${key}-error`} className={styles.error}>
                  {errors[key]}
                </span>
              )}
            </label>
          ))}
          <label className={`${styles.field} ${styles.wide}`}>
            Timezone
            <select
              value={draft.timezone}
              onChange={(event) => change("timezone", event.target.value)}
              aria-invalid={!!errors.timezone}
            >
              {[...new Set([draft.timezone, ...timezones])].map((zone) => (
                <option key={zone} value={zone}>
                  {zone.replaceAll("_", " ")}
                </option>
              ))}
            </select>
            {errors.timezone && <span className={styles.error}>{errors.timezone}</span>}
          </label>
          <label className={`${styles.field} ${styles.wide}`}>
            About you
            <textarea
              name="bio"
              rows={4}
              value={draft.bio}
              placeholder="A favorite genre, a film you can’t forget, or a little about yourself…"
              onChange={(event) => change("bio", event.target.value)}
              aria-invalid={!!errors.bio}
            />
            <span className={styles.hint}>This appears on your public profile.</span>
            {errors.bio && <span className={styles.error}>{errors.bio}</span>}
          </label>
        </div>
        <section id="privacy" className={styles.privacy}>
          <div className={styles.privacyTitle}>
            <ShieldCheck size={21} />
            <h2>Profile privacy</h2>
          </div>
          <label className={styles.privacyOption}>
            <span>
              <strong>Private profile</strong>
              <span>Keep your public profile hidden from other members.</span>
            </span>
            <input
              type="checkbox"
              role="switch"
              checked={draft.is_private}
              onChange={(event) => change("is_private", event.target.checked)}
            />
          </label>
          {errors.is_private && <p className={styles.error}>{errors.is_private}</p>}
        </section>
      </fieldset>
      {errors.form && <FeedbackAlert tone="error">{errors.form}</FeedbackAlert>}
      {message && <FeedbackAlert tone="success">{message}</FeedbackAlert>}
      <div className={styles.actions}>
        <p>Your story. Your space.</p>
        <Button
          type="button"
          variant="outline"
          className="h-11 rounded-full px-5"
          disabled={!dirty || saving}
          onClick={reset}
        >
          Discard changes
        </Button>
        <Button type="submit" className="h-11 rounded-full px-6" disabled={!dirty || saving}>
          {saving ? <LoaderCircle size={16} className="animate-spin" /> : <Check size={16} />} Save
          changes
        </Button>
      </div>
    </form>
  );
}
