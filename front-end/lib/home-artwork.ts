/** Check actual image loading before home cards are shown; shared across feeds. */
const checks = new Map<string, Promise<boolean>>();
export function hasHomeArtwork(src: string | null | undefined): Promise<boolean> {
  if (!src?.trim()) return Promise.resolve(false);
  const cached = checks.get(src);
  if (cached) return cached;
  const pending = new Promise<boolean>((resolve) => {
    const image = new window.Image();
    const finish = (valid: boolean) => {
      clearTimeout(timer);
      image.onload = null;
      image.onerror = null;
      resolve(valid);
    };
    const timer = window.setTimeout(() => finish(false), 8000);
    image.onload = () => finish(image.naturalWidth > 0 && image.naturalHeight > 0);
    image.onerror = () => finish(false);
    image.src = src;
  });
  if (checks.size >= 300) checks.delete(checks.keys().next().value!);
  checks.set(src, pending);
  void pending.then((valid) => {
    if (!valid) checks.delete(src);
  });
  return pending;
}
export async function withHomeArtwork<
  T extends { poster_path: string | null; backdrop_path?: string | null },
>(items: T[]): Promise<T[]> {
  const valid: T[] = [];
  for (let start = 0; start < items.length; start += 6) {
    const batch = await Promise.all(
      items.slice(start, start + 6).map(async (item) => {
        if (!(await hasHomeArtwork(item.poster_path))) return null;
        const backdrop =
          item.backdrop_path && (await hasHomeArtwork(item.backdrop_path))
            ? item.backdrop_path
            : null;
        return {
          ...item,
          ...(item.backdrop_path !== undefined ? { backdrop_path: backdrop } : {}),
        };
      }),
    );
    for (const item of batch) if (item) valid.push(item);
  }
  return valid;
}
