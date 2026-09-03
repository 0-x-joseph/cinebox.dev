"use client"

import Image from "next/image"
import * as React from "react"

import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"

interface AuthFormProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "content" | "onSubmit"> {
  logoSrc: string
  logoAlt?: string
  title: string
  description?: string
  content?: React.ReactNode
  primaryAction: { label: string; icon?: React.ReactNode; onClick: () => void; disabled?: boolean }
  secondaryActions?: { label: string; icon?: React.ReactNode; onClick: () => void }[]
  skipAction?: { label: string; onClick: () => void }
  footerContent?: React.ReactNode
  onSubmit?: React.FormEventHandler<HTMLFormElement>
}

const AuthForm = React.forwardRef<HTMLDivElement, AuthFormProps>(({ className, logoSrc, logoAlt = "Company Logo", title, description, content, primaryAction, secondaryActions, skipAction, footerContent, onSubmit, ...props }, ref) => (
  <div className={cn("flex flex-col items-center justify-center", className)}>
    <Card ref={ref} className={cn("w-full max-w-sm animate-in fade-in-0 zoom-in-95 slide-in-from-bottom-4 duration-500")} {...props}>
      <CardHeader className="text-center">
        <div className="mb-4 flex justify-center"><Image src={logoSrc} alt={logoAlt} width={48} height={48} className="rounded-[4px] object-contain" /></div>
        <CardTitle className="text-2xl font-semibold tracking-tight">{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent className="grid gap-4">
        {onSubmit ? <form onSubmit={onSubmit} className="grid gap-4">{content}<Button type="submit" disabled={primaryAction.disabled} className="w-full transition-transform hover:scale-[1.03]">{primaryAction.icon}{primaryAction.label}</Button></form> : <>{content}<Button onClick={primaryAction.onClick} disabled={primaryAction.disabled} className="w-full transition-transform hover:scale-[1.03]">{primaryAction.icon}{primaryAction.label}</Button></>}
        {secondaryActions && secondaryActions.length > 0 && <><div className="relative my-1"><div className="absolute inset-0 flex items-center"><span className="w-full border-t" /></div><div className="relative flex justify-center text-xs uppercase"><span className="bg-background px-2 text-muted-foreground">or</span></div></div><div className="grid gap-2">{secondaryActions.map((action) => <Button key={action.label} variant="secondary" className="w-full" onClick={action.onClick}>{action.icon}{action.label}</Button>)}</div></>}
      </CardContent>
      {skipAction && <CardFooter className="flex flex-col"><Button variant="outline" className="w-full" onClick={skipAction.onClick}>{skipAction.label}</Button></CardFooter>}
    </Card>
    {footerContent && <div className="mt-6 w-full max-w-sm px-8 text-center text-sm text-muted-foreground">{footerContent}</div>}
  </div>
))
AuthForm.displayName = "AuthForm"

export { AuthForm }
