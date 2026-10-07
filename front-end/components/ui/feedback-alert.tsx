import type { ComponentProps, ReactNode } from "react"
import { CircleAlert, CircleCheck, Info } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { cn } from "@/lib/utils"

/** Shared feedback treatment. Field-level validation stays beside its input. */
export function FeedbackAlert({ tone = "error", title, children, className, ...props }: Omit<ComponentProps<"div">, "title"> & {
  tone?: "error" | "success" | "info"
  title?: ReactNode
}) {
  if (!children) return null
  const Icon = tone === "error" ? CircleAlert : tone === "success" ? CircleCheck : Info
  return <Alert variant={tone === "error" ? "destructive" : "default"}
    role={tone === "error" ? "alert" : "status"}
    className={cn("my-3 min-w-0 px-4 py-3 leading-6 [overflow-wrap:anywhere]", tone === "error" ? "border-destructive/25 bg-destructive/5" : tone === "success" ? "border-primary/25 bg-primary/5 text-primary" : "border-border", className)} {...props}>
    <Icon aria-hidden="true" className="size-4" />
    <AlertTitle>{title ?? (tone === "error" ? "Something went wrong" : tone === "success" ? "Success" : "Good to know")}</AlertTitle>
    <AlertDescription className="col-start-2 min-w-0 text-current/90 [&_button]:underline [&_button]:underline-offset-4 [&_button]:font-medium [&_button]:cursor-pointer [&_button]:min-h-10 [&_button]:mx-1">{children}</AlertDescription>
  </Alert>
}
