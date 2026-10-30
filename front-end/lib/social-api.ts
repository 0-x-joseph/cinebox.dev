import { authenticatedRequest, type PublicProfile } from "./users-api";

export type ConnectionKind = "followers" | "following";
interface FollowRecord {
  id: number;
  follower: PublicProfile;
  following: PublicProfile;
}
interface FollowPage {
  count: number;
  next: string | null;
  results: FollowRecord[];
}

async function list(username: string, kind: ConnectionKind, page = 1) {
  const route = kind === "following" ? "followings" : "followers";
  const result = await authenticatedRequest<FollowPage>(
    `social/${route}/${encodeURIComponent(username)}?page=${page}`,
  );
  if (
    !result ||
    !Array.isArray(result.results) ||
    !Number.isInteger(result.count) ||
    result.count < 0
  ) {
    throw new Error("We couldn’t load these connections. Please try again.");
  }
  // Use only a page number locally; never forward credentials to a pagination URL.
  const nextPage = result.next
    ? Number(new URL(result.next, "https://localhost").searchParams.get("page"))
    : null;
  if (nextPage !== null && (!Number.isInteger(nextPage) || nextPage <= page))
    throw new Error("We couldn’t load the next page.");
  return {
    count: result.count,
    nextPage,
    users: result.results.map((entry) => (kind === "followers" ? entry.follower : entry.following)),
  };
}

export const socialApi = {
  list,
  async followerCount(username: string) {
    const result = await authenticatedRequest<{ followers: number }>(
      `social/followers/${encodeURIComponent(username)}/count`,
    );
    if (!Number.isInteger(result?.followers) || result!.followers < 0)
      throw new Error("Couldn’t load follower count.");
    return result!.followers;
  },
  async counts(username: string) {
    const name = encodeURIComponent(username);
    const [followers, following] = await Promise.all([
      authenticatedRequest<{ followers: number }>(`social/followers/${name}/count`),
      authenticatedRequest<{ following: number }>(`social/following/${name}/count`),
    ]);
    if (
      !Number.isInteger(followers?.followers) ||
      !Number.isInteger(following?.following) ||
      followers!.followers < 0 ||
      following!.following < 0
    ) {
      throw new Error("We couldn’t refresh these counts.");
    }
    return { followers: followers!.followers, following: following!.following };
  },
  async isFollowing(viewer: string, username: string) {
    // ponytail: scan paginated followings; add a backend relationship field if large accounts make this slow.
    let page: number | null = 1;
    while (page !== null) {
      const result = await list(viewer, "following", page);
      if (result.users.some((user) => user.username === username)) return true;
      page = result.nextPage;
    }
    return false;
  },
  async toggle(userId: PublicProfile["id"]) {
    // Django user IDs are UUIDs; retain support for older numeric IDs.
    const validId =
      typeof userId === "string"
        ? /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(userId) ||
          /^[1-9]\d*$/.test(userId)
        : Number.isSafeInteger(userId) && userId > 0;
    if (!validId) throw new Error("This profile can’t be followed yet. Please refresh the page.");
    const result = await authenticatedRequest<{ status: "followed" | "unfollowed" }>(
      `social/toggle-follow/${encodeURIComponent(userId)}`,
      { method: "POST" },
    );
    if (result?.status !== "followed" && result?.status !== "unfollowed")
      throw new Error("We couldn’t confirm the follow status. Please refresh it.");
    return result.status === "followed";
  },
};
