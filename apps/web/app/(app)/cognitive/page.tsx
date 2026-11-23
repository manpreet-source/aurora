import type { Metadata } from "next";
import { CognitiveView } from "@/features/cognitive/CognitiveView";

export const metadata: Metadata = { title: "Cognitive" };

export default function Page() {
  return <CognitiveView />;
}
