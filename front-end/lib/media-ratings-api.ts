import type { MediaId } from "./media-api";
import { authenticatedRequest, ProfileError } from "./users-api";

export interface MediaRating {
  id: number;
  media: string;
  media_title: string;
  rate: number | null;
  created_at: string;
  updated_at: string;
}
function checked(value: MediaRating | null): MediaRating {
  if (
    !value ||
    (value.rate !== null &&
      (typeof value.rate !== "number" ||
        !Number.isFinite(value.rate) ||
        value.rate < 1 ||
        value.rate > 5))
  ) {
    throw new Error("The rating response could not be read.");
  }
  return value;
}
export const mediaRatingsApi = {
  remove: (id: MediaId) =>
    authenticatedRequest(`preferences/media/${encodeURIComponent(id)}/rate/delete/`, {
      method: "DELETE",
    }),
  get: async (id: MediaId): Promise<MediaRating | null> => {
    try {
      const rating = await authenticatedRequest<MediaRating>(
        `preferences/media/${encodeURIComponent(id)}/my-rate/`,
      );
      return rating === null ? null : checked(rating);
    } catch (error) {
      if (error instanceof ProfileError && error.status === 404) return null;
      throw error;
    }
  },
  save: async (id: MediaId, rate: number): Promise<MediaRating> => {
    if (!Number.isFinite(rate) || rate < 1 || rate > 5)
      throw new Error("Choose a rating from 1 to 5.");
    return checked(
      await authenticatedRequest<MediaRating>(`preferences/media/${encodeURIComponent(id)}/rate/`, {
        method: "POST",
        json: { rate },
      }),
    );
  },
};
