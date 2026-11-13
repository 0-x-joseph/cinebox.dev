"use client";

import * as React from "react";
import Link from "@/components/ui/app-link";
import { motion } from "framer-motion";
import { cn } from "@/lib/utils";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";

interface GooeyDockProps {
  className?: string;
  items: {
    icon: React.ComponentType<{ className?: string }>;
    label: string;
    href: string;
    active?: boolean;
  }[];
}

const motionQuery = "(prefers-reduced-motion: reduce)";
function subscribeMotion(change: () => void) {
  const query = window.matchMedia(motionQuery);
  query.addEventListener("change", change);
  return () => query.removeEventListener("change", change);
}
const motionSnapshot = () => window.matchMedia(motionQuery).matches;

export default function GooeyDock({ items, className }: GooeyDockProps) {
  const [hovered, setHovered] = React.useState<number | null>(null);
  const reduceMotion = React.useSyncExternalStore(subscribeMotion, motionSnapshot, () => true);
  const filterId = `goo-${React.useId().replace(/:/g, "")}`;

  return (
    <nav aria-label="App navigation" className={cn("flex justify-center", className)}>
      <svg aria-hidden="true" className="pointer-events-none absolute h-0 w-0">
        <defs>
          <filter id={filterId} x="-100%" y="-100%" width="300%" height="300%">
            <feGaussianBlur in="SourceGraphic" stdDeviation="6" result="blur" />
            <feColorMatrix
              in="blur"
              mode="matrix"
              values="1 0 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0 0 20 -5"
              result="goo"
            />
            <feBlend in="SourceGraphic" in2="goo" />
          </filter>
        </defs>
      </svg>
      <TooltipProvider delayDuration={100}>
        <div className="flex items-center gap-0.5 rounded-full backdrop-blur-xl min-[400px]:gap-1 sm:gap-3 sm:px-5">
          {items.map((item, index) => {
            const highlighted = hovered === index;
            return (
              <Tooltip key={item.href}>
                <motion.div
                  className="relative"
                  onMouseEnter={() => setHovered(index)}
                  onMouseLeave={() => setHovered(null)}
                  onFocus={() => setHovered(index)}
                  onBlur={() => setHovered(null)}
                  animate={{ scale: highlighted && !reduceMotion ? 1.12 : 1 }}
                  transition={{ type: "spring", stiffness: 300, damping: 20 }}
                >
                  <motion.div
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-1 rounded-full bg-[#45f0d0]/40"
                    style={{ filter: `url(#${filterId})` }}
                    animate={{
                      scale: highlighted && !reduceMotion ? 1.6 : 1,
                      opacity: highlighted || item.active ? 1 : 0.3,
                    }}
                    transition={{ type: "spring", stiffness: 200, damping: 25 }}
                  />
                  <TooltipTrigger asChild>
                    <Link
                      href={item.href}
                      prefetch={false}
                      aria-label={item.label}
                      aria-current={item.active ? "page" : undefined}
                      className={cn(
                        "relative grid size-10 min-[360px]:size-11 min-[400px]:size-12 sm:size-14 place-items-center rounded-full bg-[#102022]/90 text-white/60 transition-colors hover:text-[#45f0d0] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#45f0d0]",
                        item.active && "text-[#45f0d0] ring-1 ring-[#45f0d0]/50",
                      )}
                    >
                      <item.icon className="size-6" />
                      {item.active && (
                        <span
                          aria-hidden="true"
                          className="absolute -bottom-2 size-1 rounded-full bg-[#45f0d0]"
                        />
                      )}
                    </Link>
                  </TooltipTrigger>
                  <TooltipContent side="bottom">{item.label}</TooltipContent>
                </motion.div>
              </Tooltip>
            );
          })}
        </div>
      </TooltipProvider>
    </nav>
  );
}
