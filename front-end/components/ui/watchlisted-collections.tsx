import Link from "@/components/ui/app-link";
import { ArrowUpRight, Globe2, LockKeyhole } from "lucide-react";
import type { Watchlist } from "@/lib/watchlist-api";
import { collectionText, collectionCreator } from "@/lib/collection-text";
import { WatchlistArtwork } from "@/components/watchlist/watchlist-artwork";
import styles from "@/components/watchlist/watchlist.module.css";

export function WatchlistedCollections({ collections }: { collections: Watchlist[] }) {
  return (
    <div className={styles.collectionsGrid}>
      {collections.slice(0, 5).map((collection) => (
        <Link
          key={collection.id}
          className={styles.collectionCard}
          href={`/watchlists/${collection.id}`}
        >
          <WatchlistArtwork list={collection} />
          <div className={styles.collectionBody}>
            <div className={styles.collectionHeading}>
              <div>
                <h3>{collectionText(collection.name)}</h3>
                <p>{collectionCreator(collection.owner_username)}</p>
              </div>
              <ArrowUpRight className={styles.collectionArrow} size={19} aria-hidden="true" />
            </div>
            <div className={styles.collectionMeta}>
              <span>
                {collection.item_count ?? "—"} {collection.item_count === 1 ? "title" : "titles"}
              </span>
              <span>
                {collection.visibility === "private" ? (
                  <LockKeyhole size={13} aria-hidden="true" />
                ) : (
                  <Globe2 size={13} aria-hidden="true" />
                )}
                {collection.visibility === "private" ? "Private" : "Public"}
              </span>
            </div>
          </div>
        </Link>
      ))}
    </div>
  );
}

export function WatchlistedCollectionsSkeleton() {
  return (
    <div className={styles.collectionsGrid} aria-label="Loading collections" role="status">
      {Array.from({ length: 5 }, (_, index) => (
        <div className={styles.collectionSkeleton} key={index}>
          <div className={styles.collectionSkeletonArtwork} />
          <div className={styles.collectionSkeletonBody}>
            <span />
            <span />
            <span />
          </div>
        </div>
      ))}
    </div>
  );
}
