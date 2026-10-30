import { DiscoverExperience } from "@/components/discover/discover-experience";

export default async function DiscoverPage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string | string[] }>;
}) {
  const { q } = await searchParams;
  const query = (typeof q === "string" ? q : "").trim();
  return <DiscoverExperience key={query} initialQuery={query} />;
}
