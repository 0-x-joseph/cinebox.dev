"use client";

import { useEffect, useState } from "react";
import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { communityApi, type RatingStats } from "@/lib/community-api";

export function CommunityRating({ mediaId }: { mediaId: string | number }) {
  const [data, setData] = useState<RatingStats | null>(null);
  const [error, setError] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    const load = () => {
      void communityApi
        .stats(mediaId)
        .then((value) => {
          if (active) {
            setData(value);
            setError(false);
          }
        })
        .catch(() => {
          if (active) setError(true);
        });
    };
    load();
    window.addEventListener("ratings-changed", load);
    return () => {
      active = false;
      window.removeEventListener("ratings-changed", load);
    };
  }, [mediaId, revision]);
  return (
    <section aria-label="CineBox community rating" className="border-b border-white/10 py-5">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-white/60">
        CineBox community rating
      </h2>
      {error ? (
        <FeedbackAlert tone="error">
          Couldn’t load community ratings.{" "}
          <button className="underline" onClick={() => setRevision((value) => value + 1)}>
            Retry statistics
          </button>
        </FeedbackAlert>
      ) : !data ? (
        <p role="status">Loading ratings…</p>
      ) : (
        <>
          <p className="mt-3 text-2xl">
            {data.average === null ? "—" : data.average.toFixed(1)}{" "}
            <span className="text-sm text-white/60">/ 5</span>
          </p>
          <p className="mt-1 text-sm text-white/60">
            {data.count ? `${data.count} community ratings` : "No community ratings yet."}
          </p>
          {data.count > 0 && (
            <ul aria-label="Rating distribution" className="mt-3 space-y-2 text-xs">
              {Object.entries(data.distribution)
                .sort(([a], [b]) => Number(b) - Number(a))
                .map(([score, count]) => (
                  <li key={score} className="grid grid-cols-[3rem_1fr_2rem] items-center gap-2">
                    <span>{Number(score)} / 5</span>
                    <meter
                      aria-label={`${score} star ratings`}
                      min={0}
                      max={data.count}
                      value={count}
                      className="w-full accent-[#45f0d0]"
                    />
                    <span>{count}</span>
                  </li>
                ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
