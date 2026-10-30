import { mediaApi } from "./media-api";

/** Rolling release windows; evaluated at request time, never frozen at build time. */
export type HomeTimeWindow = "day" | "week";

export function homeDiscoveryQueries(now = new Date(), window: HomeTimeWindow = "week") {
  const date = (offset: number) => {
    const value = new Date(now);
    value.setUTCDate(value.getUTCDate() + offset);
    return value.toISOString().slice(0, 10);
  };
  const common = { include_adult: "false", language: "en-US", page: 1 };
  return {
    nowPlaying: {
      ...common,
      include_video: "false",
      sort_by: "popularity.desc",
      with_release_type: "2|3",
      "release_date.gte": date(window === "day" ? 0 : -6),
      "release_date.lte": date(0),
    },
    comingSoon: {
      ...common,
      include_video: "false",
      sort_by: "primary_release_date.asc",
      "primary_release_date.gte": date(1),
      "primary_release_date.lte": date(90),
    },
    onAir: {
      ...common,
      sort_by: "popularity.desc",
      "air_date.gte": date(0),
      "air_date.lte": date(7),
    },
    topRated: {
      ...common,
      sort_by: "vote_average.desc",
      "vote_count.gte": 300,
      "primary_release_date.lte": date(0),
    },
  };
}

export const homeDiscovery = {
  trending: (window: HomeTimeWindow = "day") => mediaApi.trending(window),
  nowPlaying: (window: HomeTimeWindow = "week") =>
    mediaApi
      .discoverMovies(homeDiscoveryQueries(new Date(), window).nowPlaying)
      .then((page) => page.results),
  comingSoon: () =>
    mediaApi.discoverMovies(homeDiscoveryQueries().comingSoon).then((page) => page.results),
  onAir: () => mediaApi.discoverTv(homeDiscoveryQueries().onAir).then((page) => page.results),
  topRated: () =>
    mediaApi.discoverMovies(homeDiscoveryQueries().topRated).then((page) => page.results),
};
