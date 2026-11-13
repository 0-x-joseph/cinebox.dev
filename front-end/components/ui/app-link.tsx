"use client";

import NextLink from "next/link";
import type { ComponentProps } from "react";

// Route prefetches can preload CSS that stays unused until navigation.
// Keep this default consistent for navigation, cards, and links inside pages.
export default function AppLink({ prefetch = false, ...props }: ComponentProps<typeof NextLink>) {
  return <NextLink {...props} prefetch={prefetch} />;
}
