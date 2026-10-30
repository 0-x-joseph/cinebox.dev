"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import { Film } from "lucide-react";
import { mediaApi, type MediaType } from "@/lib/media-api";
import styles from "./response.module.css";

const posters = new Map<string, Promise<string | null>>();
function loadPoster(type: MediaType, id: number) {
  const key = `${type}:${id}`;
  let request = posters.get(key);
  if (!request) {
    request = (type === "movie" ? mediaApi.movie(id) : mediaApi.tv(id))
      .then((media) => media.poster_path)
      .catch(() => {
        posters.delete(key);
        return null;
      });
    if (posters.size >= 150) posters.delete(posters.keys().next().value!);
    posters.set(key, request);
  }
  return request;
}
export default function MoviePoster({
  type,
  id,
  title,
}: {
  type: MediaType;
  id: number;
  title: string;
}) {
  const [poster, setPoster] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    void loadPoster(type, id).then((value) => {
      if (active) setPoster(value);
    });
    return () => {
      active = false;
    };
  }, [type, id]);
  return (
    <span className={styles.art}>
      {poster && !failed ? (
        <Image
          src={poster}
          alt={`${title} poster`}
          width={96}
          height={144}
          unoptimized
          onError={() => setFailed(true)}
        />
      ) : (
        <Film size={23} aria-hidden />
      )}
    </span>
  );
}
