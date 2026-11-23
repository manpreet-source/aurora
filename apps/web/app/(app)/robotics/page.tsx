import type { Metadata } from "next";
import { RoboticsView } from "@/features/robotics/RoboticsView";

export const metadata: Metadata = { title: "Robotics" };

export default function RoboticsPage() {
  return <RoboticsView />;
}
