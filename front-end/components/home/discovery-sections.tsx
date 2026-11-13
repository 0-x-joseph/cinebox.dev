"use client";

import { collectionText, collectionCreator } from "@/lib/collection-text";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import Image from "next/image";
import Link from "@/components/ui/app-link";
import { ArrowRight, Film, Layers, Star } from "lucide-react";
import { TrendingRail } from "./trending-rail";
import { hasHomeArtwork, withHomeArtwork } from "@/lib/home-artwork";
import { AirplaneWindowGallery } from "@/components/ui/airplane-window-gallery";
import CarouselCard from "@/components/ui/carousel-card";
import SocialCards from "@/components/ui/card-fan-carousel";
import { homeDiscovery, type HomeTimeWindow } from "@/lib/home-discovery";
import { tmdbImage, type MediaItem } from "@/lib/media-api";
import { watchlistApi, type Watchlist } from "@/lib/watchlist-api";
import styles from "./discovery-sections.module.css";

const mediaHref = (item: MediaItem) => `/media/${item.media_type || "movie"}/${item.tmdb_id}`;
type CollectionPreview = Watchlist & { posters: { src: string; title: string }[] };
const collections = async (): Promise<CollectionPreview[]> => {
  const page = await watchlistApi.browse("public");
  return Promise.all(
    page.results.slice(0, 6).map(async (item) => {
      // Missing or unavailable artwork must not hide a public collection.
      const detail = await watchlistApi.detail(item.id).catch(() => null);
      const candidates = (detail?.items ?? [])
        .filter((title) => title.media_poster)
        .map((title) => ({
          src: tmdbImage(title.media_poster, "w500")!,
          title: title.media_title,
        }));
      const checked = await Promise.all(
        candidates.map(async (poster) => ((await hasHomeArtwork(poster.src)) ? poster : null)),
      );
      const posters = checked
        .filter((poster): poster is { src: string; title: string } => poster !== null)
        .slice(0, 3);
      return { ...item, item_count: item.item_count ?? detail?.item_count, posters };
    }),
  );
};

function Feed<T>({
  title,
  eyebrow,
  description,
  load,
  children,
  link = "/discover",
  compact = false,
  controls,
}: {
  title: string;
  eyebrow: string;
  description: string;
  load: () => Promise<T[]>;
  children: (items: T[]) => ReactNode;
  link?: string;
  compact?: boolean;
  controls?: ReactNode;
}) {
  const [state, setState] = useState<{ items: T[]; loading: boolean; error: boolean }>({
    items: [],
    loading: true,
    error: false,
  });
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    load()
      .then(async (items) => {
        if (items.length && "poster_path" in (items[0] as object))
          return (await withHomeArtwork(items as unknown as MediaItem[])) as unknown as T[];
        return items;
      })
      .then((items) => {
        if (active) setState({ items, loading: false, error: false });
      })
      .catch(() => {
        if (active) setState({ items: [], loading: false, error: true });
      });
    return () => {
      active = false;
    };
  }, [load, revision]);
  return (
    <section
      className={`${styles.section} ${compact ? styles.compactSection : ""}`}
      aria-label={title}
    >
      <header className={styles.heading}>
        <div>
          <p>{eyebrow}</p>
          <h2>
            {title}
            <span>.</span>
          </h2>
          <div className={styles.description}>{description}</div>
        </div>
        <Link href={link}>
          {compact ? "See all" : "Explore more"} <ArrowRight size={16} />
        </Link>
      </header>
      {controls}
      {state.loading ? (
        <div className={styles.loading} role="status">
          Loading {title.toLowerCase()}…
          <div aria-hidden className={styles.skeletons}>
            <i />
            <i />
            <i />
          </div>
        </div>
      ) : state.error ? (
        <div className={styles.state} role="alert">
          <p>We couldn’t load {title.toLowerCase()}.</p>
          <button
            onClick={() => {
              setState({ items: [], loading: true, error: false });
              setRevision((value) => value + 1);
            }}
          >
            Try again <ArrowRight size={16} />
          </button>
        </div>
      ) : state.items.length === 0 ? (
        <p className={styles.state}>
          No {title.toLowerCase()} available right now. Check back soon.
        </p>
      ) : (
        children(state.items)
      )}
    </section>
  );
}

function Artwork({ item, wide = false }: { item: MediaItem; wide?: boolean }) {
  const [failed, setFailed] = useState(false);
  const src = wide ? item.backdrop_path || item.poster_path : item.poster_path;
  return src && !failed ? (
    <Image
      unoptimized
      src={src}
      alt=""
      fill
      sizes={wide ? "(max-width: 640px) 85vw, 400px" : "180px"}
      className="object-cover"
      onError={() => setFailed(true)}
    />
  ) : (
    <Film className={styles.fallback} aria-hidden />
  );
}
function Rating({ item }: { item: MediaItem }) {
  return typeof item.vote_average === "number" && item.vote_average > 0 ? (
    <span className={styles.rating}>
      <Star size={12} aria-hidden />
      {item.vote_average.toFixed(1)} <span className="sr-only">out of 10 on TMDB</span>
    </span>
  ) : null;
}
function NowPlaying({ items }: { items: MediaItem[] }) {
  return (
    <SocialCards
      cards={items
        .slice(0, 14)
        .map((item) => ({ imgUrl: item.poster_path!, alt: item.title, linkUrl: mediaHref(item) }))}
    />
  );
}
function TimeWindowButtons({
  value,
  onChange,
  label,
}: {
  value: HomeTimeWindow;
  onChange: (value: HomeTimeWindow) => void;
  label: string;
}) {
  return (
    <div className={styles.timeWindows} role="group" aria-label={`${label} time window`}>
      {(
        [
          ["week", "This Week"],
          ["day", "Today"],
        ] as const
      ).map(([window, title]) => (
        <button
          key={window}
          type="button"
          aria-pressed={value === window}
          onClick={() => onChange(window)}
        >
          {title}
        </button>
      ))}
    </div>
  );
}
function TimedFeed({ kind }: { kind: "trending" | "nowPlaying" }) {
  const [window, setWindow] = useState<HomeTimeWindow>("week");
  const load = useCallback(() => homeDiscovery[kind](window), [kind, window]);
  const title = kind === "trending" ? "Trending" : "Now Playing";
  return (
    <Feed
      key={window}
      title={title}
      eyebrow={kind === "trending" ? "IN THE CONVERSATION" : "THE BIG SCREEN"}
      description={
        kind === "trending"
          ? "The films and series everyone is discovering."
          : window === "day"
            ? "Theatrical releases today."
            : "Theatrical releases from the last seven days."
      }
      compact={kind === "trending"}
      load={load}
      controls={<TimeWindowButtons value={window} onChange={setWindow} label={title} />}
    >
      {(items) => {
        if (kind === "nowPlaying") return <NowPlaying items={items} />;
        return <TrendingRail items={items} />;
      }}
    </Feed>
  );
}
function OnAir({ items }: { items: MediaItem[] }) {
  return (
    <AirplaneWindowGallery
      items={items.slice(0, 12).map((item) => ({
        id: item.tmdb_id,
        src: item.poster_path,
        backdrop: item.backdrop_path,
        title: item.title,
        caption: item.overview,
        rating: item.vote_average,
        href: `/media/tv/${item.tmdb_id}`,
      }))}
    />
  );
}
function TopRated({ items }: { items: MediaItem[] }) {
  return (
    <div className={styles.ranking}>
      {items.slice(0, 10).map((item, index) => (
        <Link href={mediaHref(item)} key={item.tmdb_id} className={styles.rankCard}>
          <span className={styles.rank}>{String(index + 1).padStart(2, "0")}</span>
          <div className={styles.rankPoster}>
            <Artwork item={item} />
          </div>
          <div>
            <h3>{item.title}</h3>
            <p>{item.release_date?.slice(0, 4) || "Film"}</p>
            <Rating item={item} />
          </div>
        </Link>
      ))}
    </div>
  );
}
function CollectionPoster({ src, title }: { src: string; title: string }) {
  const [failed, setFailed] = useState(false);
  return failed ? (
    <Film className={styles.fallback} aria-label={title} />
  ) : (
    <Image
      unoptimized
      src={src}
      alt={title}
      fill
      sizes="110px"
      className="object-cover"
      onError={() => setFailed(true)}
    />
  );
}
function CommunityCollections({ items }: { items: CollectionPreview[] }) {
  return (
    <div className={styles.collectionGrid}>
      {items.map((item) => (
        <article className={styles.cleanCollection} key={item.id}>
          <Link
            className={styles.collectionPosters}
            href={`/watchlists/${item.id}`}
            aria-label={`Open collection: ${collectionText(item.name)}`}
          >
            {item.posters.length ? (
              item.posters.map((poster, index) => (
                <div key={`${poster.src}-${index}`}>
                  <CollectionPoster src={poster.src} title={poster.title} />
                </div>
              ))
            ) : (
              <Layers size={48} aria-label="Collection artwork unavailable" />
            )}
          </Link>
          <h3>{collectionText(item.name)}</h3>
          <p className={styles.collectionQuote}>
            {collectionText(item.description) || "No description provided."}
          </p>
          <Link
            className={styles.readMore}
            href={`/watchlists/${item.id}`}
            aria-label={`Read more: ${collectionText(item.name)}`}
          >
            Read more <ArrowRight size={13} />
          </Link>
          <div className={styles.collectionFooter}>
            <Link href={`/users/${encodeURIComponent(item.owner_username)}`}>
              <span className={styles.creatorAvatar} aria-hidden>
                {item.owner_username.slice(0, 2).toUpperCase()}
              </span>
              {collectionCreator(item.owner_username)}
            </Link>
            <span>
              {typeof item.item_count === "number"
                ? `${item.item_count} titles`
                : "Public collection"}
            </span>
          </div>
        </article>
      ))}
    </div>
  );
}
export function DiscoverySections() {
  return (
    <div className={styles.discovery}>
      <TimedFeed kind="trending" />
      <TimedFeed kind="nowPlaying" />
      <Feed
        title="Coming Soon"
        eyebrow="NEXT ON THE BIG SCREEN"
        description="New stories arriving in the next 90 days."
        load={homeDiscovery.comingSoon}
      >
        {(items) => <CarouselCard items={items} />}
      </Feed>
      <Feed
        title="Community Collections"
        eyebrow="BETTER TOGETHER"
        description="A different perspective. A new favorite. Lists made by fellow fans."
        load={collections}
        link="/watchlists"
        compact
      >
        {(items) => <CommunityCollections items={items} />}
      </Feed>
      <Feed
        title="On the Air"
        eyebrow="ONE MORE EPISODE"
        description="Series with episodes airing in the next seven days."
        load={homeDiscovery.onAir}
      >
        {(items) => <OnAir items={items} />}
      </Feed>
      <Feed
        title="Top Rated"
        eyebrow="WORTH YOUR TIME"
        description="Highly rated films with at least 300 TMDB votes."
        load={homeDiscovery.topRated}
      >
        {(items) => <TopRated items={items} />}
      </Feed>
    </div>
  );
}
