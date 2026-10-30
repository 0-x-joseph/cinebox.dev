export type MovieType = {
  name: string;
  description: string;
};

export const movieTypes: MovieType[] = [
  {
    name: "Action",
    description: "Big set pieces, clean momentum, and films built around physical stakes.",
  },
  {
    name: "Drama",
    description: "Character-first stories where emotion, conflict, and consequence lead.",
  },
  {
    name: "Sci-Fi",
    description: "Future worlds, strange technology, space travel, and speculative ideas.",
  },
  {
    name: "Horror",
    description: "Fear, atmosphere, tension, and the thrill of watching from behind your hands.",
  },
  {
    name: "Comedy",
    description: "Light, sharp, absurd, or chaotic films made to land with a laugh.",
  },
  {
    name: "Romance",
    description: "Connection, longing, heartbreak, and the films people save for soft nights.",
  },
  {
    name: "Thriller",
    description: "Mysteries, pressure, danger, and stories that keep tightening the frame.",
  },
  {
    name: "Animation",
    description: "Hand-drawn, stop-motion, and digital cinema with impossible visual freedom.",
  },
  {
    name: "Documentary",
    description: "Real stories, real people, and cinema that turns attention into discovery.",
  },
  {
    name: "Fantasy",
    description: "Mythic worlds, magical rules, and stories that bend reality with style.",
  },
];
