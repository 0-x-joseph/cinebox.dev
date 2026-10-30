"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Star, Trophy } from "lucide-react";
import styles from "./top-rated.module.css";
import { communityApi, mediaHref, type RatingStats, type TopRated } from "@/lib/community-api";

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

export function TopRatedTitles() {
  const [items, setItems] = useState<TopRated[] | null>(null);
  const [error, setError] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    communityApi
      .top()
      .then((value) => {
        if (active) {
          setItems(value);
          setError(false);
        }
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
    };
  }, [revision]);
  return (
    <section aria-labelledby="community-top-title" className={styles.section}>
      <header className={styles.header}>
        <div>
          <p className={styles.eyebrow}>
            <Trophy size={14} aria-hidden /> THE COMMUNITY SELECTION
          </p>
          <h2 id="community-top-title">
            Top rated <span>by CineBox</span>
          </h2>
          <p className={styles.subtitle}>
            Great stories. High praise. Your next watch, chosen by the community.
          </p>
        </div>
        <div className={styles.legend}>
          <Star size={16} aria-hidden />
          <span>
            Rated by members<small>Scores out of 5</small>
          </span>
        </div>
      </header>
      {error ? (
        <FeedbackAlert tone="error">
          Couldn’t load top-rated titles.{" "}
          <button onClick={() => setRevision((value) => value + 1)}>Retry top-rated titles</button>
        </FeedbackAlert>
      ) : !items ? (
        <p role="status" className={styles.state}>
          Loading the community’s favorites…
        </p>
      ) : !items.length ? (
        <div className={styles.state}>
          <Star size={24} aria-hidden />
          <p>The next favorite starts with you.</p>
          <span>Rate a title to help build the community selection.</span>
        </div>
      ) : (
        <ol className={styles.list}>
          {items.map((item, index) => {
            const href = mediaHref(item.id);
            const content = (
              <>
                <span className={styles.rank} aria-label={`Rank ${index + 1}`}>
                  {String(index + 1).padStart(2, "0")}
                </span>
                <div className={styles.title}>
                  <span className={styles.category}>
                    {item.id.endsWith("_tv") ? "TV SERIES" : "FILM"}
                    {index === 0 && <span className={styles.favorite}>COMMUNITY FAVORITE</span>}
                  </span>
                  <h3>{item.title}</h3>
                  <span className={styles.votes}>
                    {item.votes.toLocaleString()}{" "}
                    {item.votes === 1 ? "member rating" : "member ratings"}
                  </span>
                </div>
                <div className={styles.score}>
                  <span>
                    <Star size={14} aria-hidden />
                    {item.avg_rate.toFixed(1)}
                  </span>
                  <small>/ 5</small>
                </div>
                {href && <ArrowUpRight size={18} className={styles.arrow} aria-hidden />}
              </>
            );
            return (
              <li key={item.id} data-first={index === 0}>
                {href ? (
                  <Link href={href} aria-label={item.title} className={styles.card}>
                    {content}
                  </Link>
                ) : (
                  <div className={styles.card}>{content}</div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
