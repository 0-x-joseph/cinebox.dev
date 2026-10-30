import { notFound } from "next/navigation";
import { WatchlistDetail } from "@/components/watchlist/watchlist-detail";
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id) || !Number.isSafeInteger(Number(id)) || Number(id) < 1) notFound();
  return <WatchlistDetail key={id} id={Number(id)} />;
}
