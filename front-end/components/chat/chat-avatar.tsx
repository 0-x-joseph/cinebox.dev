"use client";

import Avatar, { type AvatarSize } from "@/components/ui/components-primitives-avatar";

export function ChatAvatar({
  className,
  size = "sm",
  blinking = true,
}: {
  className?: string;
  size?: AvatarSize;
  blinking?: boolean;
}) {
  return (
    <Avatar decorative color="turquoise" size={size} blinking={blinking} className={className} />
  );
}
