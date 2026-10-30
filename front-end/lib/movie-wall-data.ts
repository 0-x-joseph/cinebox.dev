import type { DriftWallItem } from "@/components/landing/drift-wall";

const tmdbPoster = (path: string) => `https://image.tmdb.org/t/p/w342${path}`;

export const movieWallItems: DriftWallItem[] = [
  {
    image: tmdbPoster("/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg"),
    title: "Interstellar",
  },
  {
    image: tmdbPoster("/qJ2tW6WMUDux911r6m7haRef0WH.jpg"),
    title: "The Dark Knight",
  },
  {
    image: tmdbPoster("/pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg"),
    title: "Fight Club",
  },
  {
    image: tmdbPoster("/39wmItIWsg5sZMyRUHLkWBcuVCM.jpg"),
    title: "Spirited Away",
  },
  {
    image: tmdbPoster("/d5iIlFn5s0ImszYzBPb8JPIfbXD.jpg"),
    title: "Pulp Fiction",
  },
  {
    image: tmdbPoster("/3bhkrj58Vtu7enYsRolD1fZdja1.jpg"),
    title: "The Godfather",
  },
  {
    image: tmdbPoster("/uDO8zWDhfWwoFdKS4fzkUJt0Rf0.jpg"),
    title: "La La Land",
  },
  {
    image: tmdbPoster("/gajva2L0rPYkEWjzgFlBXCAVBE5.jpg"),
    title: "Blade Runner 2049",
  },
  {
    image: tmdbPoster("/w3LxiVYdWWRvEVdn5RYq6jIqkb1.jpg"),
    title: "Everything Everywhere All at Once",
  },
  {
    image: tmdbPoster("/1pdfLvkbY9ohJlCjQH2CZjjYVvJ.jpg"),
    title: "Dune: Part Two",
  },
  {
    image: tmdbPoster("/7IiTTgloJzvGI1TAYymCfbfl3vT.jpg"),
    title: "Parasite",
  },
  {
    image: tmdbPoster("/oYuLEt3zVCKq57qu2F8dT7NIa6f.jpg"),
    title: "Inception",
  },
];
