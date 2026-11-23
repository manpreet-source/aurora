import type { Metadata } from "next";
import { LearningView } from "@/features/learning/LearningView";

export const metadata: Metadata = { title: "Learning" };

export default function Page() {
  return <LearningView />;
}
