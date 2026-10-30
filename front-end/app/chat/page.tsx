import type { Metadata } from "next";
import { ChatPage } from "@/components/chat/chat-provider";

export const metadata: Metadata = { title: "CineBox AI — Your movie companion" };
export default function Page() {
  return <ChatPage />;
}
