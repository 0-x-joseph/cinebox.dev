import { notFound } from "next/navigation";

import { MediaDetails } from "@/components/media/media-details";

export default async function MediaPage({
  params,
}: {
  params: Promise<{ mediaType: string; tmdbId: string }>;
}) {
  const { mediaType, tmdbId } = await params;
  if (
    (mediaType !== "movie" && mediaType !== "tv") ||
    !/^[1-9]\d*$/.test(tmdbId) ||
    !Number.isSafeInteger(Number(tmdbId))
  )
    notFound();
  return (
    <MediaDetails key={`${mediaType}-${tmdbId}`} mediaType={mediaType} tmdbId={Number(tmdbId)} />
  );
}
