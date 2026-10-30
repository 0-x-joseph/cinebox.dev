import { getSession } from "./auth-session";
import { authenticatedRequest, ProfileError } from "./users-api";
import { mediaApi, type MediaId } from "./media-api";
import { resolveMediaId, watchlistApi } from "./watchlist-api";

export type Reaction = "like" | "dislike" | null;
type Entry = {
  media_id: MediaId;
  media__tmdb_id: number;
  media__media_type: string;
  value?: Reaction;
};
export type Library = { saved: Entry[]; reactions: Entry[] };

export async function loadMediaLibrary(path: string): Promise<Library> {
  const match = /^\/media\/(movie|tv)\/(\d+)\/?$/.exec(path);
  if (!match) return { saved: [], reactions: [] };
  if (!(await getSession())) throw new ProfileError(401, "Sign in to manage your library.");
  const [, type, tmdbId] = match;
  const media = await (type === "tv"
    ? mediaApi.tv(Number(tmdbId))
    : mediaApi.movie(Number(tmdbId)));
  const id = await resolveMediaId(media);
  const [saved, reaction] = await Promise.all([
    watchlistApi.saved(id),
    authenticatedRequest<{ user_reaction: Reaction }>(
      `reactions/media/${encodeURIComponent(id)}/state/`,
    ),
  ]);
  if (
    typeof saved?.in_watchlist !== "boolean" ||
    !reaction ||
    ![null, "like", "dislike"].includes(reaction.user_reaction)
  )
    throw new Error("Invalid media state response");
  const entry = { media_id: id, media__tmdb_id: Number(tmdbId), media__media_type: type };
  return {
    saved: saved.in_watchlist ? [entry] : [],
    reactions: reaction.user_reaction ? [{ ...entry, value: reaction.user_reaction }] : [],
  };
}

export function toggleReaction(id: MediaId, kind: Exclude<Reaction, null>) {
  return authenticatedRequest(`reactions/media/${encodeURIComponent(id)}/`, {
    method: "POST",
    json: { kind },
  });
}
