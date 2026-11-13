"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useEffect, useRef, useState } from "react";
import { ArrowLeft, LoaderCircle, LockKeyhole, Mail, UserRound } from "lucide-react";
import Link from "@/components/ui/app-link";
import { useRouter } from "next/navigation";

import { ProviderIcon } from "@/components/auth/provider-icon";
import { AuthField, replayErrorShake } from "@/components/auth/auth-field";
import { AuthForm } from "@/components/ui/sign-in-1";
import { GridMotion } from "@/components/ui/grid-motion";
import {
  AuthApiError,
  authApi,
  exchangeSocialSession,
  socialLoginUrl,
  type SocialProvider,
  type LoginResult,
} from "@/lib/auth-api";
import { getSession, sessionChanged } from "@/lib/auth-session";
import {
  emailFormSchema,
  passkeyLoginFormSchema,
  loginFormSchema,
  mfaFormSchema,
  registrationFormSchema,
  resetPasswordFormSchema,
  zodFieldErrors,
} from "@/lib/form-validation";
import { movieWallItems } from "@/lib/movie-wall-data";

import styles from "@/app/login/login.module.css";

type Mode = "login" | "register" | "forgot" | "reset" | "resend" | "verify" | "pending" | "mfa";

function returnPath() {
  const next = new URLSearchParams(window.location.search).get("next");
  return next &&
    /^(?:\/home|\/chat|\/chat-user|\/profile(?:\/analytics)?|\/watchlists(?:\/\d+)?|\/media\/(?:movie|tv)\/\d+|\/users\/[^/?#\\]+(?:\/watchlists)?)$/.test(
      next,
    )
    ? next
    : "/home";
}

function friendlyError(error: unknown) {
  const message = error instanceof Error ? error.message.toLowerCase() : "";
  if (message.includes("failed to fetch") || message.includes("network"))
    return "We could not reach CineBox. Check your connection and try again.";
  if (message.includes("no active account") || message.includes("invalid credentials"))
    return "That username or password is not correct. Check your details and try again.";
  return error instanceof Error && error.message
    ? error.message
    : "Something went wrong. Please try again.";
}

export function AuthExperience({
  initialMode = "login",
  uid = "",
  token = "",
  verificationKey = "",
}: {
  initialMode?: Mode;
  uid?: string;
  token?: string;
  verificationKey?: string;
}) {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>(initialMode);
  const [mfaToken, setMfaToken] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState("");
  const [registrationUncertain, setRegistrationUncertain] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [provider, setProvider] = useState<SocialProvider | null>(null);
  const socialExchange = useRef<Promise<LoginResult> | null>(null);
  const [success, setSuccess] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [attempt, setAttempt] = useState(0);
  const errorPanel = useRef<HTMLDivElement>(null);
  const submitting = useRef(false);
  const socialRedirectPending = useRef(false);

  useEffect(() => {
    const resumeAfterSocialRedirect = () => {
      // Back/Forward cache restores the existing React state and submission lock.
      // Only reset an outgoing redirect, never an active login or callback exchange.
      if (!socialRedirectPending.current) return;
      socialRedirectPending.current = false;
      submitting.current = false;
      setProvider(null);
      setLoading(false);
    };
    window.addEventListener("pageshow", resumeAfterSocialRedirect);
    return () => window.removeEventListener("pageshow", resumeAfterSocialRedirect);
  }, []);

  useEffect(() => {
    if (error) replayErrorShake(errorPanel.current);
  }, [error, attempt]);

  useEffect(() => {
    let active = true;
    async function restoreSession() {
      await Promise.resolve();
      if (!active) return;
      const social = new URLSearchParams(window.location.search).get("social");
      if (social === "error" || social === "incomplete") {
        sessionStorage.removeItem("social_return_path");
        setError(
          social === "incomplete"
            ? "Your provider could not complete registration. Check your verification email or create an account with your email address."
            : "Social sign-in was cancelled or unavailable. Please try again or sign in with your password.",
        );
        window.history.replaceState(null, "", "/login");
        return;
      }
      if (social === "callback" || social === "1") {
        setLoading(true);
        submitting.current = true;
        socialExchange.current ??= exchangeSocialSession();
        void socialExchange.current
          .then((tokens) => {
            if (!active) return;
            if (!(tokens.user?.id ?? tokens.user?.pk))
              throw new Error("Could not complete sign-in. Please try again.");
            sessionChanged();
            const next = sessionStorage.getItem("social_return_path");
            sessionStorage.removeItem("social_return_path");
            window.history.replaceState(
              null,
              "",
              `/login${next ? `?next=${encodeURIComponent(next)}` : ""}`,
            );
            setSuccess(true);
          })
          .catch((caught) => {
            if (!active) return;
            setError(caught instanceof Error ? caught.message : "Could not complete sign-in.");
            window.history.replaceState(null, "", "/login");
          })
          .finally(() => {
            if (active) {
              setLoading(false);
              submitting.current = false;
            }
          });
        return;
      }
      if (initialMode === "login") {
        try {
          if ((await getSession()) && active) router.replace(returnPath());
        } catch {
          /* Keep sign-in available when the backend cannot restore a session. */
        }
      }
    }
    void restoreSession();
    return () => {
      active = false;
    };
  }, [router, initialMode]);

  useEffect(() => {
    if (!success) return;
    const timer = window.setTimeout(() => router.replace(returnPath()), 1200);
    return () => window.clearTimeout(timer);
  }, [router, success]);

  const startSocialLogin = (selected: SocialProvider) => {
    if (submitting.current) return;
    submitting.current = true;
    setProvider(selected);
    setLoading(true);
    setError("");
    try {
      sessionStorage.setItem("social_return_path", returnPath());
      socialRedirectPending.current = true;
      window.location.assign(socialLoginUrl(selected));
    } catch (caught) {
      socialRedirectPending.current = false;
      submitting.current = false;
      setProvider(null);
      setLoading(false);
      setError(friendlyError(caught));
    }
  };

  const signInWithPasskey = async () => {
    if (submitting.current) return;
    const validation = passkeyLoginFormSchema.safeParse({ username });
    if (!validation.success) return;
    if (!window.PublicKeyCredential?.parseRequestOptionsFromJSON) {
      setError("Passkeys are not supported in this browser. Please sign in with your password.");
      return;
    }
    submitting.current = true;
    setLoading(true);
    setError("");
    try {
      const options = await authApi.beginPasskey(validation.data.username);
      const credential = (await navigator.credentials.get({
        publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options),
      })) as PublicKeyCredential | null;
      if (!credential) throw new Error("Passkey sign-in was cancelled. Please try again.");
      const result = await authApi.completePasskey(options.session_id, credential.toJSON());
      if (!(result.user?.id ?? result.user?.pk))
        throw new Error("Could not complete passkey sign-in. Please try again.");
      sessionChanged();
      setSuccess(true);
    } catch (caught) {
      setError(
        caught instanceof DOMException && caught.name === "NotAllowedError"
          ? "Passkey sign-in was cancelled or timed out. Try again or use your password."
          : friendlyError(caught),
      );
    } finally {
      submitting.current = false;
      setLoading(false);
    }
  };

  const changeMode = (nextMode: Mode) => {
    setRegistrationUncertain(false);
    setMode(nextMode);
    setMessage("");
    setError("");
    setFieldErrors({});
    setPassword("");
    setConfirmPassword("");
    setMfaCode("");
    setMfaToken("");
  };

  const clearError = (name: string) => {
    setFieldErrors((current) => ({
      ...current,
      [name]: "",
      ...(name === "password" ? { confirmPassword: "" } : {}),
    }));
    setError("");
  };

  const run = async () => {
    if (submitting.current) return;
    setAttempt((current) => current + 1);
    const invalid: Record<string, string> = {};
    const values = { username, email, password, confirmPassword, code: mfaCode };
    if (mode === "login") {
      const validation = loginFormSchema.safeParse({ username, password });
      if (!validation.success) Object.assign(invalid, zodFieldErrors(validation.error));
      else Object.assign(values, validation.data);
    } else if (mode === "register") {
      const validation = registrationFormSchema.safeParse({
        username,
        email,
        password,
        confirmPassword,
      });
      if (!validation.success) Object.assign(invalid, zodFieldErrors(validation.error));
      else Object.assign(values, validation.data);
    } else if (mode === "forgot" || mode === "resend" || mode === "pending") {
      const validation = emailFormSchema.safeParse({ email });
      if (!validation.success) Object.assign(invalid, zodFieldErrors(validation.error));
      else Object.assign(values, validation.data);
    } else if (mode === "reset") {
      const validation = resetPasswordFormSchema.safeParse({ password, confirmPassword });
      if (!validation.success) Object.assign(invalid, zodFieldErrors(validation.error));
      else Object.assign(values, validation.data);
    } else if (mode === "mfa") {
      const validation = mfaFormSchema.safeParse({ code: mfaCode });
      if (!validation.success) Object.assign(invalid, zodFieldErrors(validation.error));
      else Object.assign(values, validation.data);
    }
    if (mode === "reset" && (!uid || !token)) {
      setError("This reset link is incomplete. Request a new password reset email.");
      return;
    }
    if (mode === "verify" && !verificationKey) {
      setError("This verification link is incomplete. Request a new verification email.");
      return;
    }
    if (mode === "mfa" && invalid.code) {
      invalid.mfaCode = invalid.code;
      delete invalid.code;
    }
    setFieldErrors(invalid);
    setError("");
    setMessage("");
    if (Object.keys(invalid).length) {
      document.getElementById(Object.keys(invalid)[0])?.focus();
      return;
    }
    submitting.current = true;
    setLoading(true);
    setMessage("");
    setError("");
    try {
      if (mode === "login" || mode === "mfa") {
        const result =
          mode === "mfa"
            ? await authApi.verifyMfa(mfaToken, values.code)
            : await authApi.login(values.username, values.password);
        if (result.mfa_required && result.ephemeral_token) {
          setMfaToken(result.ephemeral_token);
          setMfaCode("");
          setPassword("");
          setMode("mfa");
          return;
        }
        if (!(result.user?.id ?? result.user?.pk))
          throw new Error("Sign-in returned an invalid response. Please try again.");
        sessionChanged();
        setSuccess(true);
        setMessage("Signed in successfully.");
      } else if (mode === "register") {
        await authApi.register(
          values.username,
          values.email,
          values.password,
          values.confirmPassword,
        );
        changeMode("pending");
      } else if (mode === "forgot") {
        await authApi.forgotPassword(values.email);
        setMessage(
          "If an account exists for that email, you will receive a password reset link. Check your inbox and spam folder.",
        );
      } else if (mode === "resend" || mode === "pending") {
        await authApi.resendEmail(values.email);
        changeMode("pending");
        setMessage(
          "If this address needs verification, a new verification email has been sent. Check your inbox and spam folder.",
        );
      } else if (mode === "verify") {
        await authApi.verifyEmail(verificationKey);
        changeMode("login");
        setMessage("Email verified. You can sign in now.");
      } else {
        await authApi.resetPassword(uid, token, values.password, values.confirmPassword);
        changeMode("login");
        setMessage("Password updated. You can sign in now.");
      }
    } catch (caught) {
      if (
        mode === "login" &&
        caught instanceof AuthApiError &&
        /email.*not.*verified|e-mail.*not.*verified|email_not_verified/i.test(caught.message)
      ) {
        setRegistrationUncertain(true);
        setError(
          "Please verify your email before signing in. Check your inbox or request another verification email below.",
        );
        return;
      }
      if (mode === "verify" && caught instanceof AuthApiError && caught.status === 404) {
        setError(
          "This verification link is invalid, expired, or already used. If you already verified your email, sign in. Otherwise, request a new verification email below.",
        );
        return;
      }
      if (mode === "register" && (!(caught instanceof AuthApiError) || caught.status >= 500)) {
        setRegistrationUncertain(true);
        setError(
          "We could not finish registration. Your account may already have been created, but we could not confirm that the verification email was sent. Try requesting a verification email below.",
        );
        return;
      }
      if (
        (mode === "pending" || mode === "resend") &&
        caught instanceof AuthApiError &&
        caught.status >= 500
      ) {
        setError("We could not send the verification email. Please try again later.");
        return;
      }
      if (
        caught instanceof AuthApiError &&
        (caught.status === 429 ||
          caught.status >= 500 ||
          (mode === "login" && caught.status === 401))
      ) {
        setError(
          caught.status === 429
            ? "Too many attempts. Please wait a little before trying again."
            : caught.status >= 500
              ? "CineBox is temporarily unavailable. Please try again shortly."
              : "That username or password is not correct. Check your details and try again.",
        );
        return;
      }
      if (
        mode === "reset" &&
        caught instanceof AuthApiError &&
        (caught.fieldErrors.uid || caught.fieldErrors.token)
      ) {
        setError("This password reset link is invalid or expired. Request a new reset link below.");
        return;
      }
      if (caught instanceof AuthApiError) {
        const fieldMap: Record<string, string> = {
          code: "mfaCode",
          username: "username",
          email: "email",
          password: "password",
          password1: "password",
          password2: "confirmPassword",
          new_password1: "password",
          new_password2: "confirmPassword",
        };
        const mapped: Record<string, string> = {};
        const general: string[] = [];
        for (const [key, message] of Object.entries(caught.fieldErrors)) {
          if (!message) continue;
          if (fieldMap[key]) mapped[fieldMap[key]] = message;
          else general.push(message);
        }
        setFieldErrors(mapped);
        setError(general.join(" ") || (Object.keys(mapped).length ? "" : friendlyError(caught)));
        document.getElementById(Object.keys(mapped)[0])?.focus();
      } else {
        setError(friendlyError(caught));
      }
    } finally {
      submitting.current = false;
      setLoading(false);
    }
  };

  const title =
    mode === "mfa"
      ? "Verify your sign-in"
      : mode === "login"
        ? "Welcome back"
        : mode === "register"
          ? "Join CineBox"
          : mode === "pending"
            ? "Check your email"
            : mode === "resend"
              ? "Request verification email"
              : mode === "verify"
                ? "Verify your email"
                : mode === "forgot"
                  ? "Find your way back"
                  : "Create a new password";
  const description =
    mode === "mfa"
      ? "Enter the code from your authenticator app or an unused recovery code."
      : mode === "login"
        ? "Your next great watch is waiting."
        : mode === "register"
          ? "Build your personal movie universe."
          : mode === "pending"
            ? "Open the verification link in your inbox to confirm your account."
            : mode === "resend"
              ? "Enter your email to resend the verification link."
              : mode === "verify"
                ? "Confirm your email address to finish setting up your account."
                : mode === "forgot"
                  ? "We will help you get back into your account."
                  : "Choose a new password for your account.";
  const content = (
    <div className="grid gap-5">
      {mode === "mfa" && (
        <AuthField
          id="mfaCode"
          name="code"
          label="Authentication code"
          value={mfaCode}
          onChange={(event) => {
            setMfaCode(event.target.value);
            clearError("mfaCode");
          }}
          autoComplete="one-time-code"
          required
          disabled={loading}
          error={fieldErrors.mfaCode}
          attempt={attempt}
        />
      )}
      {mode === "pending" && (
        <FeedbackAlert tone="info" title="Check your inbox">
          <p>
            Check your inbox at <strong className="break-all">{email}</strong> for your verification
            link.
          </p>
          <p className="mt-2 text-white/60">
            If it does not arrive, check your spam folder or request another email below.
          </p>
        </FeedbackAlert>
      )}
      {(mode === "login" || mode === "register") && (
        <AuthField
          key="username"
          id="username"
          name="username"
          label="Username"
          value={username}
          onChange={(event) => {
            setUsername(event.target.value);
            clearError("username");
          }}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          placeholder="Your username"
          required
          disabled={loading}
          error={fieldErrors.username}
          attempt={attempt}
        />
      )}
      {(mode === "register" || mode === "forgot" || mode === "resend") && (
        <AuthField
          key="email"
          id="email"
          name="email"
          label="Email address"
          type="email"
          value={email}
          onChange={(event) => {
            setEmail(event.target.value);
            clearError("email");
          }}
          autoComplete="email"
          placeholder="you@example.com"
          required
          disabled={loading}
          error={fieldErrors.email}
          attempt={attempt}
        />
      )}
      {(mode === "login" || mode === "register" || mode === "reset") && (
        <AuthField
          key={`password-${mode}`}
          id="password"
          name="password"
          label={mode === "reset" ? "New password" : "Password"}
          type="password"
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
            clearError("password");
          }}
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          placeholder={mode === "login" ? "Enter your password" : "Create a password"}
          hint={mode === "register" ? "Use a unique password you do not use elsewhere." : undefined}
          required
          disabled={loading}
          error={fieldErrors.password}
          attempt={attempt}
        />
      )}
      {(mode === "register" || mode === "reset") && (
        <AuthField
          key={`confirm-${mode}`}
          id="confirmPassword"
          name="confirmPassword"
          label="Confirm password"
          type="password"
          value={confirmPassword}
          onChange={(event) => {
            setConfirmPassword(event.target.value);
            clearError("confirmPassword");
          }}
          autoComplete="new-password"
          placeholder="Re-enter your password"
          required
          disabled={loading}
          error={fieldErrors.confirmPassword}
          attempt={attempt}
        />
      )}
      {Object.values(fieldErrors).some(Boolean) && (
        <p role="alert" className="sr-only">
          Please check the highlighted fields.{" "}
          {Object.values(fieldErrors).filter(Boolean).join(" ")}
        </p>
      )}
      {error && (
        <FeedbackAlert
          tone="error"
          ref={errorPanel}
          tabIndex={-1}
          onAnimationEnd={() => errorPanel.current?.classList.remove("is-shaking")}
        >
          {error}
        </FeedbackAlert>
      )}
      {(mode === "verify" || registrationUncertain) && (
        <button
          type="button"
          disabled={loading}
          className="text-sm text-[#45f0d0] hover:underline disabled:opacity-50"
          onClick={() => changeMode("resend")}
        >
          Resend verification email
        </button>
      )}
      {mode === "reset" && (
        <button
          type="button"
          disabled={loading}
          className="text-sm text-[#45f0d0] hover:underline"
          onClick={() => changeMode("forgot")}
        >
          Request a new reset link
        </button>
      )}
      {message && <FeedbackAlert tone="success">{message}</FeedbackAlert>}
    </div>
  );

  const posterItems = movieWallItems.map((item) => item.image);

  if (success)
    return (
      <main
        className={`${styles.page} relative flex min-h-screen items-center justify-center p-5 text-white`}
      >
        <GridMotion items={posterItems} gradientColor="#122521" />
        <div className={`${styles.success} relative z-10 w-full max-w-sm text-center`}>
          <FeedbackAlert tone="success" title={<h1>You are in.</h1>}>
            Returning to CineBox...
          </FeedbackAlert>
          <div className={styles.progress} />
        </div>
      </main>
    );

  return (
    <main className={`${styles.page} relative min-h-screen p-5 text-white md:p-8`}>
      <GridMotion items={posterItems} gradientColor="#122521" />
      <Link
        href="/"
        prefetch={false}
        className="relative z-10 inline-flex items-center gap-2 text-sm text-white/55 transition hover:text-white"
      >
        <ArrowLeft className="h-4 w-4" /> Home
      </Link>
      <div className="relative z-10 mx-auto grid min-h-[calc(100vh-4rem)] max-w-6xl items-center gap-12 pt-14 lg:grid-cols-[1fr_420px] lg:gap-24 lg:pt-0">
        <section className="hidden lg:block">
          <p className="text-xs font-semibold uppercase tracking-[0.32em] text-[#45f0d0]">
            CineBox / personal cinema
          </p>
          <h1 className="mt-7 max-w-xl text-6xl font-black leading-[0.96] tracking-tight">
            Find the films that stay with you.
          </h1>
          <p className="mt-7 max-w-md text-lg leading-8 text-white/50">
            Keep your favorites close, discover something unexpected, and make every watch feel like
            an event.
          </p>
          <div className="mt-14 flex items-center gap-3 text-sm text-white/35">
            <LockKeyhole className="h-4 w-4 text-[#45f0d0]" /> A quiet place for your movie life
          </div>
        </section>
        <AuthForm
          className={styles.form}
          logoSrc="/favicon.ico"
          logoAlt="CineBox"
          title={title}
          description={description}
          content={content}
          formProps={{ noValidate: true, "aria-busy": loading }}
          onSubmit={(event) => {
            event.preventDefault();
            void run();
          }}
          primaryAction={{
            label: loading
              ? mode === "register"
                ? "Creating account…"
                : mode === "login"
                  ? "Signing in…"
                  : "Please wait…"
              : mode === "mfa"
                ? "Verify sign-in"
                : mode === "login"
                  ? "Sign in"
                  : mode === "register"
                    ? "Create account"
                    : mode === "forgot"
                      ? "Send reset link"
                      : mode === "resend" || mode === "pending"
                        ? "Resend verification email"
                        : mode === "verify"
                          ? "Verify email"
                          : "Update password",
            icon: loading ? (
              <LoaderCircle className="mr-2 h-4 w-4 animate-spin" />
            ) : mode === "forgot" ? (
              <Mail className="mr-2 h-4 w-4" />
            ) : (
              <UserRound className="mr-2 h-4 w-4" />
            ),
            onClick: run,
            disabled: loading,
          }}
          secondaryActions={
            mode === "login" || mode === "register"
              ? [
                  ...(mode === "login"
                    ? [
                        {
                          label: "Sign in with a passkey",
                          onClick: () => {
                            void signInWithPasskey();
                          },
                        },
                      ]
                    : []),
                  {
                    label: provider === "google" ? "Connecting to Google…" : "Continue with Google",
                    icon: <ProviderIcon provider="google" />,
                    onClick: () => startSocialLogin("google"),
                  },
                  {
                    label: provider === "42" ? "Connecting to 42…" : "Continue with 42",
                    icon: <ProviderIcon provider="42" />,
                    onClick: () => startSocialLogin("42"),
                  },
                ]
              : undefined
          }
          skipAction={
            mode === "login"
              ? { label: "Forgot password?", onClick: () => changeMode("forgot") }
              : { label: "Back to sign in", onClick: () => changeMode("login") }
          }
          footerContent={
            mode === "login" || mode === "register" ? (
              <span>
                {mode === "login" ? "New to CineBox? " : "Already have an account? "}
                <button
                  type="button"
                  disabled={loading}
                  className="font-medium text-[#45f0d0] underline-offset-4 hover:underline disabled:opacity-50"
                  onClick={() => changeMode(mode === "login" ? "register" : "login")}
                >
                  {mode === "login" ? "Create an account" : "Sign in"}
                </button>
              </span>
            ) : (
              <span>Your next favorite film starts here.</span>
            )
          }
        />
      </div>
    </main>
  );
}
