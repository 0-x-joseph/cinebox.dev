"use client";

import { authenticatorFormSchema, passkeyNameFormSchema } from "@/lib/form-validation";
import { ChangePassword } from "./change-password";
import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import { cookieFetch } from "@/lib/auth-session";
import { AuthApiError } from "@/lib/auth-api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Setup = { secret: string; activation_token: string; qr_code_data_uri: string };
type Passkey = { id: string | number; name: string };

async function securityRequest<T>(
  path: string,
  method = "GET",
  body?: Record<string, unknown>,
): Promise<T> {
  const response = await cookieFetch(`auth/${path}`, {
    method,
    headers: { "Content-Type": "application/json" },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (response.status === 204) return undefined as T;
  const payload = await response.json();
  if (!response.ok) {
    if (response.status === 429)
      throw new Error("Too many attempts. Please wait before trying again.");
    if (response.status === 401) throw new Error("Your session expired. Please sign in again.");
    if (response.status >= 500)
      throw new Error("Account security is temporarily unavailable. Please try again.");
    throw new AuthApiError(payload, response.status);
  }
  return (payload.data ?? payload) as T;
}

export function AccountSecurity({ hasPassword }: { hasPassword: boolean }) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [keys, setKeys] = useState<Passkey[]>([]);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [codes, setCodes] = useState<string[]>([]);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const lock = useRef(false);

  async function reload() {
    const [status, passkeys] = await Promise.all([
      securityRequest<{ mfa_enabled: boolean }>("mfa/status/"),
      securityRequest<Passkey[] | { results: Passkey[] }>("passkeys/"),
    ]);
    setEnabled(status.mfa_enabled);
    setKeys(Array.isArray(passkeys) ? passkeys : passkeys.results);
  }
  useEffect(() => {
    let active = true;
    Promise.all([
      securityRequest<{ mfa_enabled: boolean }>("mfa/status/"),
      securityRequest<Passkey[] | { results: Passkey[] }>("passkeys/"),
    ])
      .then(([status, passkeys]) => {
        if (active) {
          setEnabled(status.mfa_enabled);
          setKeys(Array.isArray(passkeys) ? passkeys : passkeys.results);
        }
      })
      .catch(() => {
        if (active) setError("We could not load account security. Please try again.");
      });
    return () => {
      active = false;
    };
  }, []);

  async function run(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
    } catch (caught) {
      setError(
        caught instanceof DOMException && caught.name === "NotAllowedError"
          ? "Passkey setup was cancelled or timed out. Please try again."
          : caught instanceof Error
            ? caught.message
            : "We could not save this change. Please try again.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  function validatedCode() {
    const result = authenticatorFormSchema.safeParse({ code });
    if (!result.success) throw new Error(result.error.issues[0].message);
    return result.data.code;
  }

  async function addPasskey() {
    const passkey = passkeyNameFormSchema.parse({ name });
    if (!window.PublicKeyCredential?.parseCreationOptionsFromJSON)
      throw new Error("Passkeys are not supported in this browser.");
    const options = await securityRequest<PublicKeyCredentialCreationOptionsJSON>(
      "passkeys/register/begin/",
      "POST",
      { name: passkey.name },
    );
    const credential = (await navigator.credentials.create({
      publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options),
    })) as PublicKeyCredential | null;
    if (!credential) throw new Error("Passkey setup was cancelled.");
    await securityRequest("passkeys/register/complete/", "POST", {
      credential: credential.toJSON(),
      name: passkey.name,
    });
    await reload();
    setName("");
    setMessage("Passkey added. You can use it to sign in.");
  }

  return (
    <section id="security" aria-labelledby="security-title" className="grid gap-5 p-6 md:p-10">
      <div>
        <h2 id="security-title" className="text-xl font-semibold">
          Account security
        </h2>
        <p className="mt-2 text-sm text-white/60">Manage your authenticator and passkeys.</p>
      </div>
      {error && <FeedbackAlert tone="error">{error}</FeedbackAlert>}
      {message && <FeedbackAlert tone="success">{message}</FeedbackAlert>}
      <fieldset disabled={busy} className="grid gap-4">
        <legend className="mb-3 font-medium">Two-factor authentication</legend>
        {enabled === null ? (
          <Button variant="outline" onClick={() => void run(reload)}>
            Reload security settings
          </Button>
        ) : (
          <p className="text-sm text-white/60">
            {enabled
              ? "Your authenticator is enabled."
              : "Add a code from your authenticator app to password sign-in."}
          </p>
        )}
        {enabled === false && !setup && (
          <Button
            variant="outline"
            onClick={() =>
              void run(async () => {
                setSetup(await securityRequest<Setup>("mfa/totp/activate/"));
              })
            }
          >
            Set up authenticator
          </Button>
        )}
        {setup && (
          <div className="grid gap-3 rounded-lg border border-white/15 p-4">
            <p className="text-sm">
              Scan this code in your authenticator app, or enter the setup key manually.
            </p>
            {setup.qr_code_data_uri && (
              <Image
                src={setup.qr_code_data_uri}
                alt="Authenticator setup QR code"
                width={180}
                height={180}
                unoptimized
                className="bg-white p-2"
              />
            )}
            <code className="break-all text-sm">{setup.secret}</code>
          </div>
        )}
        {(setup || enabled) && (
          <>
            <label htmlFor="security-code" className="text-sm">
              Authenticator code
            </label>
            <Input
              id="security-code"
              autoComplete="one-time-code"
              value={code}
              onChange={(event) => setCode(event.target.value)}
              placeholder="Enter the current code"
            />
          </>
        )}
        {setup && (
          <div className="flex flex-wrap gap-3">
            <Button
              disabled={!code.trim()}
              onClick={() =>
                void run(async () => {
                  const result = await securityRequest<{ recovery_codes: string[] }>(
                    "mfa/totp/activate/",
                    "POST",
                    { activation_token: setup.activation_token, code: validatedCode() },
                  );
                  setCodes(result.recovery_codes);
                  setSetup(null);
                  setCode("");
                  setEnabled(true);
                  setMessage("Authenticator enabled. Save your recovery codes somewhere safe.");
                })
              }
            >
              Enable authenticator
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setSetup(null);
                setCode("");
              }}
            >
              Cancel setup
            </Button>
          </div>
        )}
        {enabled && (
          <div className="flex flex-wrap gap-3">
            <Button
              variant="outline"
              disabled={!code.trim()}
              onClick={() =>
                void run(async () => {
                  await securityRequest("mfa/totp/deactivate/", "POST", { code: validatedCode() });
                  setEnabled(false);
                  setCode("");
                  setCodes([]);
                  setMessage("Authenticator disabled.");
                })
              }
            >
              Disable authenticator
            </Button>
            <Button
              variant="outline"
              onClick={() =>
                void run(async () => {
                  const result = await securityRequest<{ codes: string[] }>(
                    "mfa/recovery-codes/",
                    "POST",
                    {},
                  );
                  setCodes(result.codes);
                })
              }
            >
              Show recovery codes
            </Button>
            <Button
              variant="outline"
              onClick={() => {
                if (
                  window.confirm("Replace your recovery codes? Your saved codes will stop working.")
                )
                  void run(async () => {
                    const result = await securityRequest<{ codes: string[] }>(
                      "mfa/recovery-codes/regenerate/",
                      "POST",
                      {},
                    );
                    setCodes(result.codes);
                    setMessage("Recovery codes replaced. Save the new codes.");
                  });
              }}
            >
              Replace recovery codes
            </Button>
          </div>
        )}
        {!!codes.length && (
          <div className="grid gap-3 rounded-lg border border-white/15 p-4">
            <p className="text-sm">
              Each recovery code works once. Keep these codes private and store them somewhere safe.
            </p>
            <pre className="whitespace-pre-wrap break-all text-sm">{codes.join("\n")}</pre>
            <Button variant="ghost" onClick={() => setCodes([])}>
              Hide recovery codes
            </Button>
          </div>
        )}
      </fieldset>
      <fieldset
        disabled={busy || enabled === null}
        className="grid gap-3 border-t border-white/10 pt-5"
      >
        <legend className="font-medium">Passkeys</legend>
        <label htmlFor="passkey-name" className="text-sm">
          Name for your new passkey
        </label>
        <Input
          id="passkey-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="For example, my laptop"
          maxLength={100}
        />
        <Button variant="outline" onClick={() => void run(addPasskey)}>
          Add a passkey
        </Button>
        <ul className="grid gap-3">
          {keys.map((key) => (
            <li key={key.id} className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <span className="break-all">{key.name || "Passkey"}</span>
              <Button
                variant="ghost"
                onClick={() => {
                  if (
                    window.confirm(
                      `Remove ${key.name || "this passkey"}? You will need another sign-in method.`,
                    )
                  )
                    void run(async () => {
                      await securityRequest(`passkeys/${encodeURIComponent(key.id)}/`, "DELETE");
                      await reload();
                      setMessage("Passkey removed.");
                    });
                }}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      </fieldset>
      {hasPassword === true && <ChangePassword />}
    </section>
  );
}
