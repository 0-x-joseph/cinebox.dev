import { WatchlistLibrary } from "@/components/watchlist/watchlist-library";
export default async function Page({ params }: { params: Promise<{ username: string }> }) {
  const { username } = await params;
  return <WatchlistLibrary key={username} username={username} />;
}
