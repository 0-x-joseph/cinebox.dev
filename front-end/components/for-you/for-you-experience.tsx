"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import Link from "@/components/ui/app-link";
import {
  ArrowLeft,
  ArrowRight,
  Film,
  LoaderCircle,
  Plus,
  RefreshCw,
  Sparkles,
  Star,
  ChevronLeft,
  ChevronRight,
  Users,
  Target,
  Tv,
} from "lucide-react";
import { getForYouFeed, type ForYouFeed, type Recommendation } from "@/lib/recommendations-api";
import { mediaApi, type MediaDetail, type MediaId } from "@/lib/media-api";
import { resolveMediaId } from "@/lib/watchlist-api";
import { SaveDialog } from "@/components/watchlist/save-dialog";
import { FeedbackAlert } from "@/components/ui/feedback-alert";
import styles from "./for-you-experience.module.css";

function Artwork({
  src,
  hero = false,
  eager = false,
}: {
  src: string | null;
  hero?: boolean;
  eager?: boolean;
}) {
  const [failed, setFailed] = useState(false);
  return src && !failed ? (
    <Image
      src={src}
      alt=""
      fill
      unoptimized
      sizes={hero ? "100vw" : "(max-width: 600px) 44vw, (max-width: 1000px) 25vw, 15vw"}
      loading={hero || eager ? "eager" : "lazy"}
      onError={() => setFailed(true)}
    />
  ) : (
    <div className={styles.fallback}>
      <Film size={48} aria-hidden="true" />
    </div>
  );
}

function WatchlistButton({
  item,
  detail,
  compact = false,
}: {
  item: Recommendation;
  detail?: MediaDetail | null;
  compact?: boolean;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [mediaId, setMediaId] = useState<MediaId | null>(null);
  const locked = useRef(false);
  async function open() {
    if (locked.current) return;
    locked.current = true;
    setPending(true);
    setError("");
    try {
      const id = await resolveMediaId({ ...item, ...detail, media_type: item.content_type });
      setMediaId(id);
    } catch {
      setError("This title couldn’t be opened in your watchlists. Please try again.");
    } finally {
      locked.current = false;
      setPending(false);
    }
  }
  return (
    <div className={compact ? styles.cardSave : styles.saveAction}>
      <button
        className={compact ? styles.saveIcon : styles.secondary}
        aria-label={`Manage watchlists for ${item.title}`}
        aria-haspopup="dialog"
        disabled={pending}
        onClick={() => void open()}
      >
        {pending ? (
          <LoaderCircle size={18} className={styles.spin} aria-hidden="true" />
        ) : (
          <Plus size={18} aria-hidden="true" />
        )}
        {!compact && <span>{pending ? "Opening…" : "Watchlist"}</span>}
      </button>
      {error && (
        <div className={styles.saveError}>
          <FeedbackAlert tone="error">
            {error}
            <button onClick={() => void open()} disabled={pending}>
              Try again
            </button>
          </FeedbackAlert>
        </div>
      )}
      {mediaId !== null && (
        <SaveDialog mediaId={mediaId} title={item.title} onClose={() => setMediaId(null)} />
      )}
    </div>
  );
}

function RecommendationCard({
  item,
  rank,
  eager = false,
}: {
  item: Recommendation;
  rank: number;
  eager?: boolean;
}) {
  const ref = useRef<HTMLElement>(null);
  const [detail, setDetail] = useState<MediaDetail | null>(null);
  useEffect(() => {
    let cancelled = false;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        observer.disconnect();
        void (item.content_type === "tv" ? mediaApi.tv(item.tmdb_id) : mediaApi.movie(item.tmdb_id))
          .then((data) => {
            if (!cancelled) setDetail(data);
          })
          .catch(() => {
            /* Optional metadata must not hide a recommendation. */
          });
      },
      { rootMargin: "100px" },
    );
    if (ref.current) observer.observe(ref.current);
    return () => {
      cancelled = true;
      observer.disconnect();
    };
  }, [item.content_type, item.tmdb_id]);
  return (
    <article ref={ref} className={styles.card}>
      <Link
        href={`/media/${item.content_type}/${item.tmdb_id}`}
        className={styles.cover}
        aria-label={`View details for ${item.title}`}
      >
        <Artwork src={item.poster_path} eager={eager} />
      </Link>
      <div className={styles.cardBody}>
        <div className={styles.cardTopline}>
          <span>Pick {String(rank).padStart(2, "0")}</span>
          {item.score !== undefined && (
            <span title="Recommendation score supplied by CineBox, not a movie rating">
              Score {item.score.toFixed(3)}
            </span>
          )}
        </div>
        <div className={styles.cardHeading}>
          <Link
            href={`/media/${item.content_type}/${item.tmdb_id}`}
            className={styles.cardTitle}
            title={item.title}
          >
            <h3>{item.title}</h3>
          </Link>
          <WatchlistButton item={item} detail={detail} compact />
        </div>
        <div className={styles.cardMeta}>
          {detail?.release_date && <span>{detail.release_date.slice(0, 4)} · </span>}
          <span>{item.content_type === "tv" ? "TV series" : "Movie"}</span>
        </div>
        <div className={styles.ratingSlot}>
          {!!detail?.vote_average && (
            <span className={styles.rating}>
              TMDB <Star size={12} aria-hidden="true" />{" "}
              <strong>{detail.vote_average.toFixed(1)}</strong> / 10
            </span>
          )}
        </div>
        <div className={styles.genres}>
          {detail?.genres?.slice(0, 2).map((genre) => (
            <span key={genre}>{genre}</span>
          ))}
        </div>
        {/* <div className={styles.cardReason} data-viewers={item.reason?.startsWith("Users who enjoyed") || undefined}><span className={styles.reasonLabel}>{item.reason?.startsWith("Users who enjoyed") ? <Users size={12} /> : <Sparkles size={12} />} {item.reason?.startsWith("Users who enjoyed") ? "Similar viewers" : "Why this pick"}</span><p>{item.reason?.trim() || "No recommendation reason provided."}</p></div> */}
        {/* {detail?.overview && <p className={styles.overviewPreview}>{detail.overview}</p>} */}
        {/* {detail?.overview && <details className={styles.story}><summary>About this title</summary><p>{detail.overview}</p></details>} */}
        <Link className={styles.exploreLink} href={`/media/${item.content_type}/${item.tmdb_id}`}>
          Explore {item.content_type === "tv" ? "series" : "film"} <ArrowRight size={14} />
        </Link>
      </div>
    </article>
  );
}

const PAGE_SIZE = 24;
const sources = [
  ["all", "All sources"],
  ["similarity", "Similar titles"],
  ["popularity", "Discovery"],
  ["cast", "Cast matches"],
  ["cover", "Visual matches"],
] as const;

export function ForYouExperience() {
  const [feed, setFeed] = useState<ForYouFeed | null>(null);
  const [offset, setOffset] = useState(0);
  const [requestedOffset, setRequestedOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [format, setFormat] = useState<"all" | "movie" | "tv">("all");
  const [spotlight, setSpotlight] = useState(0);
  const [reasonFilter, setReasonFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [detail, setDetail] = useState<{ key: string; data: MediaDetail } | null>(null);
  const items = (feed?.results ?? []).filter(
    (item) =>
      (format === "all" || item.content_type === format) &&
      (sourceFilter === "all" || item.match_type === sourceFilter) &&
      (reasonFilter === "all" ||
        (reasonFilter === "viewers"
          ? item.reason?.startsWith("Users who enjoyed")
          : item.reason && !item.reason.startsWith("Users who enjoyed"))),
  );
  const active = items[Math.min(spotlight, Math.max(0, items.length - 1))];
  const engineLabels: Record<string, string> = {
    "content-based": "From your taste",
    hybrid: "Your taste + similar viewers",
    "popular-fallback": "Popular discoveries",
  };
  const ranked = [...(feed?.results ?? [])].sort(
    (a, b) => (b.score ?? -Infinity) - (a.score ?? -Infinity),
  );
  const rankOf = (item: Recommendation) =>
    ranked.findIndex(
      (value) => value.tmdb_id === item.tmdb_id && value.content_type === item.content_type,
    ) + 1;
  const activeKey = active ? `${active.content_type}:${active.tmdb_id}` : "";
  const info = detail?.key === activeKey ? detail.data : null;

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void getForYouFeed(controller.signal, PAGE_SIZE, requestedOffset)
        .then((result) => {
          if (controller.signal.aborted) return;
          setFeed(result);
          setSpotlight(0);
          setOffset(requestedOffset);
          setError("");
          setLoading(false);
        })
        .catch((cause) => {
          if (!controller.signal.aborted) {
            setError(cause instanceof Error ? cause.message : "Your picks couldn’t load.");
            setLoading(false);
          }
        });
    }, 0);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [requestedOffset, revision]);

  useEffect(() => {
    const reset = () => {
      setFeed(null);
      setDetail(null);
      setOffset(0);
      setRequestedOffset(0);
      setError("");
      setLoading(true);
      setRevision((value) => value + 1);
    };
    const storage = (event: StorageEvent) => {
      if (event.key === "auth-session-event" || event.key === null) reset();
    };
    window.addEventListener("auth-session-changed", reset);
    window.addEventListener("storage", storage);
    return () => {
      window.removeEventListener("auth-session-changed", reset);
      window.removeEventListener("storage", storage);
    };
  }, []);

  useEffect(() => {
    if (!activeKey) return;
    let cancelled = false;
    const [type, id] = activeKey.split(":");
    void (type === "tv" ? mediaApi.tv(Number(id)) : mediaApi.movie(Number(id)))
      .then((data) => {
        if (!cancelled) setDetail({ key: activeKey, data });
      })
      .catch(() => {
        /* Picks remain usable without optional metadata. */
      });
    return () => {
      cancelled = true;
    };
  }, [activeKey, revision]);

  function goTo(next: number) {
    setLoading(true);
    setError("");
    setRequestedOffset(next);
    setRevision((value) => value + 1);
  }
  const range = feed?.results.length
    ? `Showing ${offset + 1}–${offset + feed.results.length}`
    : "No picks on this page";
  const filtered = format !== "all" || sourceFilter !== "all" || reasonFilter !== "all";

  return (
    <main className={styles.page}>
      <div className={styles.container}>
        <nav className={styles.breadcrumb} aria-label="Breadcrumb">
          <Link href="/home" prefetch={false}>
            Home
          </Link>
          <span>/</span>
          <span aria-current="page">For You</span>
        </nav>
        <header className={styles.intro}>
          <div>
            <span className={styles.eyebrow}>YOUR RECOMMENDATIONS</span>
            <h1>
              For You<span>.</span>
            </h1>
            <p>Discover the stories behind your next favorite.</p>
          </div>
          <Link className={styles.secondary} href="/profile/analytics" prefetch={false}>
            Your taste profile <ArrowRight size={16} />
          </Link>
        </header>
        {!feed && loading ? (
          <section
            className={styles.loading}
            role="status"
            aria-label="Finding your recommendations"
          >
            <div className={styles.heroSkeleton} />
            <div className={styles.skeletonGrid}>
              {Array.from({ length: 8 }, (_, index) => (
                <div key={index} />
              ))}
            </div>
            <p>Finding your next great watch…</p>
          </section>
        ) : !feed && error ? (
          <section className={styles.state} role="alert">
            <h2>Your picks couldn’t load.</h2>
            <p>{error}</p>
            <button className={styles.primary} onClick={() => goTo(requestedOffset)}>
              Try again
            </button>
          </section>
        ) : (
          <>
            {feed && feed.results.length > 0 && (
              <div className={styles.insights} aria-label="Recommendation overview">
                <div>
                  <Sparkles size={20} />
                  <span>Picks</span>
                  <strong>{feed.results.length}</strong>
                  <p>In your current selection</p>
                </div>
                <div>
                  <Tv size={20} />
                  <span>Films / series</span>
                  <strong>
                    {feed.results.filter((item) => item.content_type === "movie").length} /{" "}
                    {feed.results.filter((item) => item.content_type === "tv").length}
                  </strong>
                  <p>Something for every evening</p>
                </div>
                <div>
                  <Target size={20} />
                  <span>Distinct reasons</span>
                  <strong>
                    {new Set(feed.results.map((item) => item.reason?.trim()).filter(Boolean)).size}
                  </strong>
                  <p>The explanations behind these picks</p>
                </div>
                <div>
                  <Users size={20} />
                  <span>Recommendation engine</span>
                  <strong>
                    {engineLabels[feed.source] || feed.source || "Source unavailable"}
                  </strong>
                  <p>
                    {feed.source === "hybrid"
                      ? "Your taste and viewers with overlapping interests"
                      : feed.source === "popular-fallback"
                        ? "Popular titles while we learn your taste"
                        : feed.source === "content-based"
                          ? "Recommendations based on your activity"
                          : "Reported by the recommendation service"}
                  </p>
                </div>
              </div>
            )}
            <div className={styles.toolbar}>
              <div className={styles.filters} role="group" aria-label="Filter by source">
                <span>Source</span>
                {sources
                  .filter(
                    ([value]) =>
                      value === "all" ||
                      sourceFilter === value ||
                      feed?.results.some((item) => item.match_type === value),
                  )
                  .map(([value, label]) => (
                    <button
                      key={value}
                      aria-pressed={sourceFilter === value}
                      onClick={() => {
                        setSourceFilter(value);
                        setSpotlight(0);
                      }}
                    >
                      {label}
                    </button>
                  ))}
              </div>
              <div className={styles.segmented} role="group" aria-label="Recommendation reason">
                {[
                  ["all", "All reasons"],
                  ["taste", "From your taste"],
                  ["viewers", "Similar viewers"],
                ].map(([value, label]) => (
                  <button
                    key={value}
                    aria-pressed={reasonFilter === value}
                    onClick={() => {
                      setReasonFilter(value);
                      setSpotlight(0);
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className={styles.segmented} role="group" aria-label="Format">
                {(
                  [
                    ["all", "Everything"],
                    ["movie", "Films"],
                    ["tv", "Series"],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    aria-pressed={format === value}
                    onClick={() => {
                      setFormat(value);
                      setSpotlight(0);
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <span className={styles.count} role="status">
                {loading
                  ? "Loading picks…"
                  : filtered
                    ? `${items.length} of ${feed?.results.length ?? 0} picks on this page`
                    : range}
              </span>
            </div>
            {active && (
              <section className={styles.hero} aria-label="Featured recommendation">
                <div className={styles.heroImage}>
                  <Artwork
                    key={info?.backdrop_path || active.poster_path || activeKey}
                    src={info?.backdrop_path || active.poster_path}
                    hero
                  />
                </div>
                <div className={styles.heroShade} />
                <div className={styles.heroPoster}>
                  <Artwork key={activeKey} src={active.poster_path} eager />
                  <span className={styles.posterBadge}>
                    {active.content_type === "tv" ? "SERIES" : "FILM"}
                  </span>
                </div>
                <div className={styles.heroContent}>
                  <div className={styles.spotlightLine}>
                    <span className={styles.eyebrow}>
                      IN THE SPOTLIGHT ·{" "}
                      {String(Math.min(spotlight, items.length - 1) + 1).padStart(2, "0")} /{" "}
                      {items.length}
                    </span>
                    <div>
                      <button
                        aria-label="Previous spotlight"
                        disabled={items.length < 2}
                        onClick={() =>
                          setSpotlight(
                            (value) =>
                              (Math.min(value, items.length - 1) - 1 + items.length) % items.length,
                          )
                        }
                      >
                        <ChevronLeft size={18} />
                      </button>
                      <button
                        aria-label="Next spotlight"
                        disabled={items.length < 2}
                        onClick={() => setSpotlight((value) => (value + 1) % items.length)}
                      >
                        <ChevronRight size={18} />
                      </button>
                    </div>
                  </div>
                  <h2 title={active.title}>{active.title}</h2>
                  <div className={styles.metadata} tabIndex={0} aria-label="Title facts">
                    {active.score !== undefined && (
                      <span
                        className={styles.matchScore}
                        title="Recommendation score, not a movie rating"
                      >
                        #{rankOf(active)} in this selection · Score {active.score.toFixed(3)}
                      </span>
                    )}
                    {info?.release_date && <span>{info.release_date.slice(0, 4)}</span>}
                    <span>{active.content_type === "tv" ? "TV series" : "Movie"}</span>
                    {!!info?.runtime && info.runtime > 0 && (
                      <span>
                        {Math.floor(info.runtime / 60) > 0
                          ? `${Math.floor(info.runtime / 60)}h `
                          : ""}
                        {info.runtime % 60 ? `${info.runtime % 60}m` : ""}
                      </span>
                    )}
                    {!!info?.vote_average && (
                      <span className={styles.rating}>
                        TMDB <Star size={13} aria-hidden="true" />{" "}
                        <strong>{info.vote_average.toFixed(1)}</strong> / 10
                      </span>
                    )}
                  </div>
                  <div className={styles.genres} tabIndex={0} aria-label="Title genres">
                    {info?.genres?.map((genre) => (
                      <span key={genre}>{genre}</span>
                    ))}
                  </div>
                  <p
                    key={`synopsis-${activeKey}`}
                    className={styles.synopsis}
                    tabIndex={0}
                    aria-label="Synopsis"
                  >
                    {info?.overview || "Synopsis unavailable for this title."}
                  </p>
                  <div
                    key={`reason-${activeKey}`}
                    className={styles.heroReason}
                    tabIndex={0}
                    aria-label="Recommendation explanation"
                    data-viewers={active.reason?.startsWith("Users who enjoyed") || undefined}
                  >
                    <span className={styles.eyebrow}>
                      {active.reason?.startsWith("Users who enjoyed")
                        ? "FROM SIMILAR VIEWERS"
                        : "WHY THIS PICK"}
                    </span>
                    <p>{active.reason?.trim() || "No recommendation reason provided."}</p>
                  </div>
                  <div className={styles.heroActions}>
                    <Link
                      className={styles.primary}
                      href={`/media/${active.content_type}/${active.tmdb_id}`}
                    >
                      View details <ArrowRight size={16} />
                    </Link>
                    <WatchlistButton key={activeKey} item={active} detail={info} />
                  </div>
                </div>
              </section>
            )}
            <section
              className={styles.collection}
              aria-labelledby="recommendations-heading"
              aria-busy={loading}
            >
              <header className={styles.collectionHeading}>
                <span className={styles.eyebrow}>KEEP EXPLORING</span>
                <h2 id="recommendations-heading">Explore your recommendations</h2>
                <p>Every pick has a place. See the reason behind yours.</p>
              </header>

              {error && (
                <FeedbackAlert tone="error">
                  {error}
                  <button disabled={loading} onClick={() => goTo(requestedOffset)}>
                    Try again
                  </button>
                </FeedbackAlert>
              )}
              {items.length ? (
                <div className={styles.grid}>
                  {items.map((item) => (
                    <RecommendationCard
                      key={`${item.content_type}:${item.tmdb_id}`}
                      item={item}
                      rank={rankOf(item)}
                      eager={item.poster_path === active?.poster_path}
                    />
                  ))}
                </div>
              ) : (
                <div className={styles.state}>
                  <Film size={30} />
                  <h3>
                    {filtered
                      ? "No picks match these filters on this page."
                      : "Your next discovery is still out there."}
                  </h3>
                  {filtered ? (
                    <button
                      className={styles.secondary}
                      onClick={() => {
                        setFormat("all");
                        setSourceFilter("all");
                        setReasonFilter("all");
                        setSpotlight(0);
                      }}
                    >
                      Clear filters
                    </button>
                  ) : (
                    <Link className={styles.secondary} href="/discover">
                      Discover titles <ArrowRight size={16} />
                    </Link>
                  )}
                </div>
              )}
              <p className={styles.filterNote}>
                Filters and rankings apply to this selection. Recommendation scores come from
                CineBox; TMDB ratings reflect audience reviews. Similar-viewer picks are identified
                by their recommendation explanation.
              </p>
            </section>
            <aside className={styles.explanation}>
              <div>
                <h2>A little more about your picks</h2>
              </div>
              <p>
                Content picks reflect the profile built from your activity. Similar-viewer
                recommendations highlight titles enjoyed by people with overlapping taste. The
                reason on each card explains the connection; the recommendation score determines its
                rank within this selection.
              </p>
              <p>
                Keep rating titles and updating your watchlists to help CineBox learn what you
                enjoy. TMDB ratings are audience scores, separate from your recommendation ranking.
              </p>
            </aside>
            <footer className={styles.footer}>
              <Link href="/profile/analytics" prefetch={false}>
                Refine your taste profile <ArrowRight size={15} />
              </Link>
              <nav className={styles.pagination} aria-label="Recommendation pages">
                <button
                  className={styles.secondary}
                  disabled={loading || offset === 0}
                  onClick={() => goTo(Math.max(0, offset - PAGE_SIZE))}
                >
                  <ArrowLeft size={16} /> Previous
                </button>
                <span>{range}</span>
                <button
                  className={styles.primary}
                  disabled={loading || !feed?.hasMore}
                  onClick={() => goTo(feed?.nextOffset ?? offset + PAGE_SIZE)}
                >
                  Next picks <ArrowRight size={16} />
                </button>
              </nav>
              <button className={styles.refresh} disabled={loading} onClick={() => goTo(offset)}>
                <RefreshCw size={14} /> Refresh
              </button>
            </footer>
          </>
        )}
      </div>
    </main>
  );
}
