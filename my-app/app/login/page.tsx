"use client"

import { useEffect, useState } from "react"
import { ArrowLeft, Check, LoaderCircle, LockKeyhole, Mail, UserRound } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"

import { AuthForm } from "@/components/ui/sign-in-1"
import { GridMotion } from "@/components/ui/grid-motion"
import { authApi } from "@/lib/auth-api"
import { movieWallItems } from "@/lib/movie-wall-data"

import styles from "./login.module.css"

type Mode = "login" | "register" | "forgot" | "reset"

function returnPath() {
  const next = new URLSearchParams(window.location.search).get("next")
  return next && /^(?:\/profile|\/watchlists(?:\/\d+)?|\/media\/(?:movie|tv)\/\d+|\/users\/[^/?#\\]+(?:\/watchlists)?)$/.test(next) ? next : "/home"
}

const inputClass = "h-11 w-full border border-white/10 bg-white/[0.04] px-3 text-sm text-white outline-none transition placeholder:text-white/25 focus:border-[#45f0d0] focus:bg-white/[0.07]"

function friendlyError(error: unknown) {
  const message = error instanceof Error ? error.message.toLowerCase() : ""
  if (message.includes("failed to fetch") || message.includes("network")) return "We could not reach CineBox. Make sure the local backend is running and try again."
  if (message.includes("no active account") || message.includes("invalid credentials") || message.includes("authentication")) return "That username or password is not correct. Check your details and try again."
  if (message.includes("username")) return "That username is unavailable or invalid. Try another one."
  if (message.includes("password")) return "Please check your password and make sure both password fields match."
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
  const [success, setSuccess] = useState(false)

  useEffect(() => {
    if (localStorage.getItem("access_token") && localStorage.getItem("refresh_token")) {
      router.replace(returnPath())
    }
  }, [router])

  useEffect(() => {
    if (!success) return
    const timer = window.setTimeout(() => router.replace(returnPath()), 1200)
    return () => window.clearTimeout(timer)
  }, [router, success])

  const changeMode = (nextMode: Mode) => { setMode(nextMode); setMessage(""); setError("") }

  const run = async () => {
    setLoading(true); setMessage(""); setError("")
    try {
      if (mode === "login") {
        const tokens = await authApi.login(username.trim(), password)
        localStorage.setItem("access_token", tokens.access); localStorage.setItem("refresh_token", tokens.refresh)
        setSuccess(true); setMessage("Signed in successfully.")
      } else if (mode === "register") {
        await authApi.register(username.trim(), email.trim(), password); changeMode("login"); setMessage("Your account is ready. Sign in to continue.")
      } else if (mode === "forgot") {
        const result = await authApi.forgotPassword(email.trim()); if (result.reset_token) setResetToken(result.reset_token); changeMode("reset"); setMessage("Reset token requested. Enter it below to choose a new password.")
      } else {
        await authApi.resetPassword(resetToken.trim(), password, confirmPassword); changeMode("login"); setMessage("Password updated. You can sign in now.")
      }
    } catch (caught) { setError(friendlyError(caught)) } finally { setLoading(false) }
  }

  const title = mode === "login" ? "Welcome back" : mode === "register" ? "Join CineBox" : mode === "forgot" ? "Find your way back" : "Create a new password"
  const description = mode === "login" ? "Your next great watch is waiting." : mode === "register" ? "Build your personal movie universe." : mode === "forgot" ? "We will help you get back into your account." : "Use the reset token from your email."
  const content = <div className="grid gap-4">{(mode === "login" || mode === "register") && <label className="grid gap-2 text-xs font-medium uppercase tracking-[0.16em] text-white/55">Username<input className={inputClass} value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" placeholder="your username" required /></label>}{(mode === "register" || mode === "forgot") && <label className="grid gap-2 text-xs font-medium uppercase tracking-[0.16em] text-white/55">Email<input className={inputClass} type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" placeholder="you@example.com" required /></label>}{mode === "reset" && <label className="grid gap-2 text-xs font-medium uppercase tracking-[0.16em] text-white/55">Reset token<input className={inputClass} value={resetToken} onChange={(event) => setResetToken(event.target.value)} placeholder="paste your token" required /></label>}{(mode === "login" || mode === "register" || mode === "reset") && <label className="grid gap-2 text-xs font-medium uppercase tracking-[0.16em] text-white/55">Password<input className={inputClass} type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} placeholder="••••••••" required /></label>}{mode === "reset" && <label className="grid gap-2 text-xs font-medium uppercase tracking-[0.16em] text-white/55">Confirm password<input className={inputClass} type="password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} autoComplete="new-password" placeholder="••••••••" required /></label>}{(message || error) && <p role="status" className={`border px-3 py-3 text-sm leading-5 ${error ? "border-red-400/20 bg-red-400/10 text-red-200" : "border-[#45f0d0]/20 bg-[#45f0d0]/10 text-[#b8fff1]"}`}>{error || message}</p>}</div>

  const posterItems = movieWallItems.map((item) => item.image)

  if (success) return <main className={`${styles.page} relative flex min-h-screen items-center justify-center p-5 text-white`}><GridMotion items={posterItems} gradientColor="#122521" /><div className={`${styles.success} relative z-10 w-full max-w-sm text-center`}><div className={styles.successIcon}><Check /></div><h1 className="mt-7 text-3xl font-black">You are in.</h1><p className="mt-3 text-white/55">Returning to CineBox...</p><div className={styles.progress} /></div></main>

  return <main className={`${styles.page} relative min-h-screen p-5 text-white md:p-8`}><GridMotion items={posterItems} gradientColor="#122521" /><Link href="/" className="relative z-10 inline-flex items-center gap-2 text-sm text-white/55 transition hover:text-white"><ArrowLeft className="h-4 w-4" /> Home</Link><div className="relative z-10 mx-auto grid min-h-[calc(100vh-4rem)] max-w-6xl items-center gap-12 pt-14 lg:grid-cols-[1fr_420px] lg:gap-24 lg:pt-0"><section className="hidden lg:block"><p className="text-xs font-semibold uppercase tracking-[0.32em] text-[#45f0d0]">CineBox / personal cinema</p><h1 className="mt-7 max-w-xl text-6xl font-black leading-[0.96] tracking-tight">Find the films that stay with you.</h1><p className="mt-7 max-w-md text-lg leading-8 text-white/50">Keep your favorites close, discover something unexpected, and make every watch feel like an event.</p><div className="mt-14 flex items-center gap-3 text-sm text-white/35"><LockKeyhole className="h-4 w-4 text-[#45f0d0]" /> A quiet place for your movie life</div></section><AuthForm className={styles.form} logoSrc="/favicon.ico" logoAlt="CineBox" title={title} description={description} content={content} onSubmit={(event) => { event.preventDefault(); void run() }} primaryAction={{ label: loading ? "Checking..." : mode === "login" ? "Sign in" : mode === "register" ? "Create account" : mode === "forgot" ? "Send reset token" : "Update password", icon: loading ? <LoaderCircle className="mr-2 h-4 w-4 animate-spin" /> : mode === "forgot" ? <Mail className="mr-2 h-4 w-4" /> : <UserRound className="mr-2 h-4 w-4" />, onClick: run, disabled: loading }} secondaryActions={mode === "login" ? [{ label: "Create an account", onClick: () => changeMode("register") }] : undefined} skipAction={mode === "login" ? { label: "Forgot password?", onClick: () => changeMode("forgot") } : { label: "Back to sign in", onClick: () => changeMode("login")} } footerContent={<span>By continuing, you agree to the CineBox community guidelines.</span>} /></div></main>
}
