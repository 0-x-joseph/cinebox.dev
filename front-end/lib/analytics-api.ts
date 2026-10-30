import { cookieFetch } from "./auth-session";

type Share = { count: number; percentage: number };
export interface UserAnalytics {
  user_id: string;
  taste_persona: string;
  top_genre: string | null;
  critic_profile: {
    rated_titles_count: number;
    user_average: number | null;
    catalog_average: number | null;
    divergence_delta: number;
    critic_persona: string;
  };
  content_type_breakdown: {
    total_items: number;
    movie: Share;
    tv: Share;
    preferred_type: string | null;
  };
  temporal_patterns: {
    total_events: number;
    peak_time_of_day: string | null;
    peak_day_of_week: string | null;
    time_of_day_breakdown: Record<string, Share>;
    day_of_week_breakdown: Record<string, number>;
  };
  engagement_metrics: {
    discovery_ratio: number | null;
    watchlist_retention_rate: number | null;
    sentiment_approval_rate: number | null;
    rating_completion_rate: number | null;
  };
  activity_summary: {
    total_events: number;
    unique_titles: number;
    total_views: number;
    total_likes: number;
    total_dislikes: number;
    total_ratings: number;
    total_watchlist: number;
    total_searches: number;
    total_watchlist_removed: number;
    average_rating: number | null;
    action_breakdown: Record<string, number>;
  };
  genre_affinity: {
    genre_id: number;
    genre_name: string;
    affinity_score: number;
    share_percentage: number;
  }[];
  rating_distribution: (Share & { rating_bucket: number })[];
  decade_breakdown: (Share & { decade: string })[];
  generated_at: string;
}

export class AnalyticsError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function getUserAnalytics(signal: AbortSignal): Promise<UserAnalytics> {
  const response = await cookieFetch("ai/analytics/users/me/", { signal });
  if (!response.ok)
    throw new AnalyticsError(
      response.status,
      response.status === 401
        ? "Sign in to see your analytics."
        : "Your analytics couldn’t load. Please try again.",
    );
  const payload = await response.json();
  const data = payload?.data ?? payload;
  if (
    !data?.activity_summary ||
    !data?.critic_profile ||
    !data?.content_type_breakdown ||
    !data?.temporal_patterns ||
    !data?.engagement_metrics ||
    !Array.isArray(data.genre_affinity) ||
    !Array.isArray(data.rating_distribution) ||
    !Array.isArray(data.decade_breakdown)
  )
    throw new AnalyticsError(0, "The analytics service returned an unexpected response.");
  return data;
}
