import type { Metadata } from "next";
import { ForYouExperience } from "@/components/for-you/for-you-experience";

export const metadata: Metadata = {
  title: "For You | CineBox",
  description: "Discover your next watch and the reasons behind your personalized picks.",
};

export default function ForYouPage() {
  return <ForYouExperience />;
}
