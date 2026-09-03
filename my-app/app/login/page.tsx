"use client"

import { useState } from "react"
import { ArrowLeft, Mail, UserRound } from "lucide-react"
import Link from "next/link"

import { AuthForm } from "@/components/ui/sign-in-1"
import { authApi } from "@/lib/auth-api"

type Mode = "login" | "register" | "forgot" | "reset"

const inputClass = "h-10 w-full border border-input bg-background px-3 text-sm outline-none transition focus:border-[#45f0d0]"

export default function LoginPage() {
  const [mode, setMode] = useState<Mode>("login")
  const [username, setUsername] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [confirmPassword, setConfirmPassword] = useState("")
  const [resetToken, setResetToken] = useState("")
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const [signedIn, setSignedIn] = useState(false)

  const run = async () => {
    setLoading(true); setMessage(""); setError("")
    try {
      if (signedIn) {
        const refresh = localStorage.getItem("refresh_token")
        const access = localStorage.getItem("access_token")
        if (refresh) await authApi.logout(refresh, access ?? undefined)
        localStorage.removeItem("access_token"); localStorage.removeItem("refresh_token")
        setSignedIn(false); setMessage("You are signed out.")
      } else if (mode === "login") {
        const tokens = await authApi.login(username, password)
        localStorage.setItem("access_token", tokens.access); localStorage.setItem("refresh_token", tokens.refresh)
        setSignedIn(true); setMessage("You are signed in.")
      } else if (mode === "register") {
        await authApi.register(username, email, password); setMode("login"); setMessage("Account created. Sign in to continue.")
      } else if (mode === "forgot") {
        const result = await authApi.forgotPassword(email); if (result.reset_token) setResetToken(result.reset_token); setMode("reset"); setMessage("Reset instructions requested.")
      } else {
        await authApi.resetPassword(resetToken, password, confirmPassword); setMode("login"); setMessage("Password reset. You can sign in now.")
      }
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Something went wrong.") } finally { setLoading(false) }
  }

  const title = mode === "login" ? "Welcome Back" : mode === "register" ? "Create Account" : mode === "forgot" ? "Forgot Password" : "Reset Password"
  const description = mode === "login" ? "Enter your credentials to access your account." : mode === "register" ? "Create your CineBox account." : mode === "forgot" ? "Request a password reset token." : "Choose a new password for your account."
  const content = <div className="grid gap-3">{(mode === "login" || mode === "register") && <label className="grid gap-1.5 text-sm">Username<input className={inputClass} value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" required /></label>}{(mode === "register" || mode === "forgot") && <label className="grid gap-1.5 text-sm">Email<input className={inputClass} type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required /></label>}{mode === "reset" && <label className="grid gap-1.5 text-sm">Reset token<input className={inputClass} value={resetToken} onChange={(event) => setResetToken(event.target.value)} required /></label>}{(mode === "login" || mode === "register" || mode === "reset") && <label className="grid gap-1.5 text-sm">Password<input className={inputClass} type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} required /></label>}{mode === "reset" && <label className="grid gap-1.5 text-sm">Confirm password<input className={inputClass} type="password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} autoComplete="new-password" required /></label>}{(message || error) && <p className={`text-sm ${error ? "text-red-500" : "text-[#159b83]"}`}>{error || message}</p>}</div>

  return <main className="flex min-h-screen items-center justify-center bg-[#05070b] p-4 text-white"><AuthForm logoSrc="/favicon.ico" logoAlt="CineBox" title={signedIn ? "You Are Signed In" : title} description={signedIn ? "Your CineBox session is active." : description} content={content} primaryAction={{ label: loading ? "Working..." : signedIn ? "Log out" : mode === "login" ? "Sign in" : mode === "register" ? "Create account" : mode === "forgot" ? "Request reset" : "Reset password", icon: mode === "forgot" ? <Mail className="mr-2 h-4 w-4" /> : <UserRound className="mr-2 h-4 w-4" />, onClick: run, disabled: loading }} secondaryActions={!signedIn && mode === "login" ? [{ label: "Create an account", onClick: () => { setMode("register"); setMessage("") } }] : undefined} skipAction={signedIn ? undefined : mode !== "login" ? { label: "Back to sign in", onClick: () => { setMode("login"); setError(""); setMessage("") } } : { label: "Forgot password?", onClick: () => { setMode("forgot"); setMessage("") } }} footerContent={<span>By continuing, you agree to the CineBox community guidelines.</span>} /><Link href="/" className="absolute left-5 top-5 inline-flex items-center gap-2 text-sm text-white/60 transition hover:text-white"><ArrowLeft className="h-4 w-4" /> Home</Link></main>
}
