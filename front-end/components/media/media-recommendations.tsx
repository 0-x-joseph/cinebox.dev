"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useEffect, useState } from "react";
import Image from "next/image";
import Link from "@/components/ui/app-link";
import { Film } from "lucide-react";
import type { MediaType } from "@/lib/media-api";
import {
  getSimilarTitles,
  type Recommendation,
  type RecommendationMethod,
} from "@/lib/recommendations-api";

const methods = [
  { value: "description", label: "By description" },
  { value: "cast", label: "By cast & crew" },
  { value: "covers", label: "By cover art" },
] as const;

export function MediaRecommendations({
  mediaType,
  tmdbId,
}: {
  mediaType: MediaType;
  tmdbId: number;
}) {
  const [method, setMethod] = useState<RecommendationMethod>("description");
  const [items, setItems] = useState<Recommendation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getSimilarTitles(method, tmdbId, mediaType, controller.signal)
      .then((results) => {
        if (!controller.signal.aborted) setItems(results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Similar titles couldn’t load. Please try again.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [method, tmdbId, mediaType, attempt]);

  function reset() {
    setItems([]);
    setError("");
    setLoading(true);
  }

  return (
    <section aria-labelledby="recommendations-heading">
      <h2
        id="recommendations-heading"
        className="border-b border-white/10 pb-4 text-xs font-semibold uppercase tracking-[0.2em]"
      >
        Keep exploring
      </h2>
      <div role="group" aria-label="Recommendation method" className="mt-5 flex flex-wrap gap-2">
        {methods.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={method === option.value}
            onClick={() => {
              if (method === option.value) return;
              reset();
              setMethod(option.value);
            }}
            className={`min-h-11 rounded border px-3 py-2 text-xs font-medium transition focus-visible:outline-2 focus-visible:outline-[#45f0d0] ${method === option.value ? "border-[#45f0d0]/60 bg-[#45f0d0]/10 text-[#45f0d0]" : "border-white/15 text-white/65 hover:border-white/40 hover:text-white"}`}
          >
            {option.label}
          </button>
        ))}
      </div>
      <div aria-live="polite" aria-busy={loading} className="mt-6">
        {loading ? (
          <p role="status" className="py-8 text-sm text-white/60">
            Finding similar titles…
          </p>
        ) : error ? (
          <FeedbackAlert tone="error">
            <p>{error}</p>
            <button
              type="button"
              onClick={() => {
                reset();
                setAttempt((value) => value + 1);
              }}
              className="mt-3 min-h-11 text-[#45f0d0] underline"
            >
              Try again
            </button>
          </FeedbackAlert>
        ) : items.length === 0 ? (
          <p className="py-8 text-sm text-white/60">No similar titles found. Try another option.</p>
        ) : (
          <ul className="grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-4">
            {items.map((item) => (
              <li key={`${item.content_type}:${item.tmdb_id}`}>
                <Link
                  href={`/media/${item.content_type}/${item.tmdb_id}`}
                  className="group block"
                  aria-label={`View ${item.title} details`}
                >
                  <span className="relative mb-3 grid aspect-[2/3] place-items-center overflow-hidden rounded border border-white/10 bg-[#172020] transition group-hover:border-[#45f0d0]/60">
                    <Film className="text-white/25" />
                    {item.poster_path && (
                      <Image
                        src={item.poster_path}
                        alt=""
                        fill
                        unoptimized
                        sizes="(min-width: 768px) 200px, 50vw"
                        className="object-cover"
                        onError={(event) => {
                          event.currentTarget.style.opacity = "0";
                        }}
                      />
                    )}
                  </span>
                  <span className="text-sm font-medium text-white/80 group-hover:text-[#45f0d0]">
                    {item.title}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
