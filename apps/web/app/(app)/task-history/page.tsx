import type { Metadata } from "next";
import { TaskHistoryView } from "@/features/task-history/TaskHistoryView";

export const metadata: Metadata = { title: "Task history" };

export default function TaskHistoryPage() {
  return <TaskHistoryView />;
}
