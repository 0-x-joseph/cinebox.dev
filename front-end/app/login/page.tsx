"use client"

import { useEffect, useRef, useState } from "react"
import { AlertCircle, ArrowLeft, Check, LoaderCircle, LockKeyhole, Mail, UserRound } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"

import { ProviderIcon } from "@/components/auth/provider-icon"
import { AuthField, replayErrorShake } from "@/components/auth/auth-field"
import { AuthForm } from "@/components/ui/sign-in-1"
import { GridMotion } from "@/components/ui/grid-motion"
import { AuthApiError, authApi, exchangeSocialSession, socialLoginUrl, type SocialProvider } from "@/lib/auth-api"
import { movieWallItems } from "@/lib/movie-wall-data"

import styles from "./login.module.css"

type Mode = "login" | "register" | "forgot" | "reset"

function returnPath() {
  const next = new URLSearchParams(window.location.search).get("next")
  return next && /^(?:\/profile|\/watchlists(?:\/\d+)?|\/media\/(?:movie|tv)\/\d+|\/users\/[^/?#\\]+(?:\/watchlists)?)$/.test(next) ? next : "/home"
}


function friendlyError(error: unknown) {
  const message = error instanceof Error ? error.message.toLowerCase() : ""
  if (message.includes("failed to fetch") || message.includes("network")) return "We could not reach CineBox. Check your connection and try again."
  if (message.includes("no active account") || message.includes("invalid credentials") || message.includes("authentication")) return "That username or password is not correct. Check your details and try again."
  return error instanceof Error && error.message ? error.message : "Something went wrong. Please try again."
}

export default function LoginPage() {
  const router = useRouter()
  const [mode, setMode] = useState<Mode>("login")
  const [username, setUsername] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [confirmPassword, setConfirmPassword] = useState("")
  const [resetToken, setResetToken] = useState("")
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const [provider, setProvider] = useState<SocialProvider | null>(null)
  const socialExchange = useRef<Promise<{ access: string; refresh: string }> | null>(null)
  const [success, setSuccess] = useState(false)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [attempt, setAttempt] = useState(0)
  const errorPanel = useRef<HTMLDivElement>(null)
  const submitting = useRef(false)

  useEffect(() => {
    if (error) replayErrorShake(errorPanel.current)
  }, [error, attempt])

  useEffect(() => {
    let active = true
    async function restoreSession() {
      await Promise.resolve()
      if (!active) return
      const social = new URLSearchParams(window.location.search).get("social")
      if (social === "error" || social === "incomplete") {
        sessionStorage.removeItem("social_return_path")
        setError(social === "incomplete" ? "Your provider could not complete registration. Check your verification email or create an account with your email address." : "Social sign-in was cancelled or unavailable. Please try again or sign in with your password.")
        window.history.replaceState(null, "", "/login")
        return
      }
      if (social === "callback") {
        setLoading(true)
        submitting.current = true
        socialExchange.current ??= exchangeSocialSession()
        void socialExchange.current.then((tokens) => {
          if (!active) return
          localStorage.setItem("access_token", tokens.access)
          localStorage.setItem("refresh_token", tokens.refresh)
          const next = sessionStorage.getItem("social_return_path")
          sessionStorage.removeItem("social_return_path")
          window.history.replaceState(null, "", `/login${next ? `?next=${encodeURIComponent(next)}` : ""}`)
          setSuccess(true)
        }).catch((caught) => {
          if (!active) return
          setError(caught instanceof Error ? caught.message : "Could not complete sign-in.")
          window.history.replaceState(null, "", "/login")
        }).finally(() => {
          if (active) { setLoading(false); submitting.current = false }
        })
        return
      }
      if (localStorage.getItem("access_token") && localStorage.getItem("refresh_token")) {
        router.replace(returnPath())
      }
    }
    void restoreSession()
    return () => { active = false }
  }, [router])

  useEffect(() => {
    if (!success) return
    const timer = window.setTimeout(() => router.replace(returnPath()), 1200)
    return () => window.clearTimeout(timer)
  }, [router, success])

  const startSocialLogin = (selected: SocialProvider) => {
    if (submitting.current) return
    submitting.current = true
    setProvider(selected)
    setLoading(true)
    setError("")
    sessionStorage.setItem("social_return_path", returnPath())
    window.location.assign(socialLoginUrl(selected))
  }

  const changeMode = (nextMode: Mode) => {
    setMode(nextMode); setMessage(""); setError(""); setFieldErrors({})
    setPassword(""); setConfirmPassword("")
  }

  const clearError = (name: string) => {
    setFieldErrors((current) => ({ ...current, [name]: "", ...(name === "password" ? { confirmPassword: "" } : {}) }))
    setError("")
  }

  const run = async () => {
    if (submitting.current) return
    setAttempt((current) => current + 1)
    const invalid: Record<string, string> = {}
    if ((mode === "login" || mode === "register") && !username.trim()) invalid.username = "Enter your username."
    if (mode === "register" || mode === "forgot") {
      const emailInput = document.getElementById("email") as HTMLInputElement | null
      if (!email.trim() || emailInput?.validity.typeMismatch) invalid.email = "Enter a valid email address."
    }
    if (mode !== "forgot" && !password) invalid.password = "Enter your password."
    if ((mode === "register" || mode === "reset") && (!confirmPassword || password !== confirmPassword)) invalid.confirmPassword = "Your passwords need to match."
    if (mode === "reset" && !resetToken.trim()) invalid.resetToken = "Enter your reset token."
    setFieldErrors(invalid)
    setError("")
    setMessage("")
    if (Object.keys(invalid).length) {
      document.getElementById(Object.keys(invalid)[0])?.focus()
      return
    }
    submitting.current = true
    setLoading(true); setMessage(""); setError("")
    try {
      if (mode === "login") {
        const tokens = await authApi.login(username.trim(), password)
        localStorage.setItem("access_token", tokens.access); localStorage.setItem("refresh_token", tokens.refresh)
        setSuccess(true); setMessage("Signed in successfully.")
      } else if (mode === "register") {
        await authApi.register(username.trim(), email.trim(), password, confirmPassword); changeMode("login"); setMessage("Your account is ready. Sign in to continue.")
      } else if (mode === "forgot") {
        const result = await authApi.forgotPassword(email.trim()); if (result.reset_token) setResetToken(result.reset_token); changeMode("reset"); setMessage("Reset token requested. Enter it below to choose a new password.")
      } else {
        await authApi.resetPassword(resetToken.trim(), password, confirmPassword); changeMode("login"); setMessage("Password updated. You can sign in now.")
      }
    } catch (caught) {
      if (caught instanceof AuthApiError) {
        const fieldMap: Record<string, string> = { username: "username", email: "email", password: "password", password1: "password", password2: "confirmPassword", new_password1: "password", new_password2: "confirmPassword", reset_token: "resetToken" }
        const mapped: Record<string, string> = {}
        const general: string[] = []
        for (const [key, message] of Object.entries(caught.fieldErrors)) {
          if (!message) continue
          if (fieldMap[key]) mapped[fieldMap[key]] = message
          else general.push(message)
        }
        setFieldErrors(mapped)
        setError(general.join(" ") || (Object.keys(mapped).length ? "" : friendlyError(caught)))
        document.getElementById(Object.keys(mapped)[0])?.focus()
      } else {
        setError(friendlyError(caught))
      }
    } finally { submitting.current = false; setLoading(false) }
  }

  const title = mode === "login" ? "Welcome back" : mode === "register" ? "Join CineBox" : mode === "forgot" ? "Find your way back" : "Create a new password"
  const description = mode === "login" ? "Your next great watch is waiting." : mode === "register" ? "Build your personal movie universe." : mode === "forgot" ? "We will help you get back into your account." : "Use the reset token from your email."
  const content = (
    <div className="grid gap-5">
      {(mode === "login" || mode === "register") && <AuthField key="username" id="username" name="username" label="Username" value={username} onChange={(event) => { setUsername(event.target.value); clearError("username") }} autoComplete="username" autoCapitalize="none" spellCheck={false} placeholder="Your username" required disabled={loading} error={fieldErrors.username} attempt={attempt} />}
      {(mode === "register" || mode === "forgot") && <AuthField key="email" id="email" name="email" label="Email address" type="email" value={email} onChange={(event) => { setEmail(event.target.value); clearError("email") }} autoComplete="email" placeholder="you@example.com" required disabled={loading} error={fieldErrors.email} attempt={attempt} />}
      {mode === "reset" && <AuthField key="token" id="resetToken" name="resetToken" label="Reset token" value={resetToken} onChange={(event) => { setResetToken(event.target.value); clearError("resetToken") }} placeholder="Paste your reset token" required disabled={loading} error={fieldErrors.resetToken} attempt={attempt} />}
      {mode !== "forgot" && <AuthField key={`password-${mode}`} id="password" name="password" label={mode === "reset" ? "New password" : "Password"} type="password" value={password} onChange={(event) => { setPassword(event.target.value); clearError("password") }} autoComplete={mode === "login" ? "current-password" : "new-password"} placeholder={mode === "login" ? "Enter your password" : "Create a password"} hint={mode === "register" ? "Use a unique password you do not use elsewhere." : undefined} required disabled={loading} error={fieldErrors.password} attempt={attempt} />}
      {(mode === "register" || mode === "reset") && <AuthField key={`confirm-${mode}`} id="confirmPassword" name="confirmPassword" label="Confirm password" type="password" value={confirmPassword} onChange={(event) => { setConfirmPassword(event.target.value); clearError("confirmPassword") }} autoComplete="new-password" placeholder="Re-enter your password" required disabled={loading} error={fieldErrors.confirmPassword} attempt={attempt} />}
      {Object.values(fieldErrors).some(Boolean) && <p role="alert" className="sr-only">Please check the highlighted fields. {Object.values(fieldErrors).filter(Boolean).join(" ")}</p>}
      {error && <div ref={errorPanel} role="alert" tabIndex={-1} className="t-input-wrap t-input is-error flex items-start gap-3 rounded-xl border border-rose-400/25 bg-rose-400/10 p-4 text-sm leading-6 text-rose-200" onAnimationEnd={() => errorPanel.current?.classList.remove("is-shaking")}><AlertCircle className="mt-1 size-4 shrink-0" aria-hidden="true" /><p className="t-error-msg">{error}</p></div>}
      {message && <p role="status" className="rounded-xl border border-[#45f0d0]/20 bg-[#45f0d0]/10 p-4 text-sm leading-6 text-[#b8fff1]">{message}</p>}
    </div>
  )

  const posterItems = movieWallItems.map((item) => item.image)

  if (success) return <main className={`${styles.page} relative flex min-h-screen items-center justify-center p-5 text-white`}><GridMotion items={posterItems} gradientColor="#122521" /><div className={`${styles.success} relative z-10 w-full max-w-sm text-center`}><div className={styles.successIcon}><Check /></div><h1 className="mt-7 text-3xl font-black">You are in.</h1><p className="mt-3 text-white/55">Returning to CineBox...</p><div className={styles.progress} /></div></main>

  return <main className={`${styles.page} relative min-h-screen p-5 text-white md:p-8`}><GridMotion items={posterItems} gradientColor="#122521" /><Link href="/" className="relative z-10 inline-flex items-center gap-2 text-sm text-white/55 transition hover:text-white"><ArrowLeft className="h-4 w-4" /> Home</Link><div className="relative z-10 mx-auto grid min-h-[calc(100vh-4rem)] max-w-6xl items-center gap-12 pt-14 lg:grid-cols-[1fr_420px] lg:gap-24 lg:pt-0"><section className="hidden lg:block"><p className="text-xs font-semibold uppercase tracking-[0.32em] text-[#45f0d0]">CineBox / personal cinema</p><h1 className="mt-7 max-w-xl text-6xl font-black leading-[0.96] tracking-tight">Find the films that stay with you.</h1><p className="mt-7 max-w-md text-lg leading-8 text-white/50">Keep your favorites close, discover something unexpected, and make every watch feel like an event.</p><div className="mt-14 flex items-center gap-3 text-sm text-white/35"><LockKeyhole className="h-4 w-4 text-[#45f0d0]" /> A quiet place for your movie life</div></section><AuthForm className={styles.form} logoSrc="/favicon.ico" logoAlt="CineBox" title={title} description={description} content={content} formProps={{ noValidate: true, "aria-busy": loading }} onSubmit={(event) => { event.preventDefault(); void run() }} primaryAction={{ label: loading ? (mode === "register" ? "Creating account…" : mode === "login" ? "Signing in…" : "Please wait…") : mode === "login" ? "Sign in" : mode === "register" ? "Create account" : mode === "forgot" ? "Send reset token" : "Update password", icon: loading ? <LoaderCircle className="mr-2 h-4 w-4 animate-spin" /> : mode === "forgot" ? <Mail className="mr-2 h-4 w-4" /> : <UserRound className="mr-2 h-4 w-4" />, onClick: run, disabled: loading }} secondaryActions={mode === "login" || mode === "register" ? [
      { label: provider === "google" ? "Connecting to Google…" : "Continue with Google", icon: <ProviderIcon provider="google" />, onClick: () => startSocialLogin("google") },
      { label: provider === "42" ? "Connecting to 42…" : "Continue with 42", icon: <ProviderIcon provider="42" />, onClick: () => startSocialLogin("42") },
    ] : undefined} skipAction={mode === "login" ? { label: "Forgot password?", onClick: () => changeMode("forgot") } : { label: "Back to sign in", onClick: () => changeMode("login")} } footerContent={mode === "login" || mode === "register" ? <span>{mode === "login" ? "New to CineBox? " : "Already have an account? "}<button type="button" disabled={loading} className="font-medium text-[#45f0d0] underline-offset-4 hover:underline disabled:opacity-50" onClick={() => changeMode(mode === "login" ? "register" : "login")}>{mode === "login" ? "Create an account" : "Sign in"}</button></span> : <span>Your next favorite film starts here.</span>} /></div></main>
}
