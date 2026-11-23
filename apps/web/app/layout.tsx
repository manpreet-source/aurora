import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Aurora", template: "%s · Aurora" },
  description: "Aurora research platform",
};

export const viewport: Viewport = { themeColor: "#050914", colorScheme: "dark" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-bg text-text antialiased">{children}</body>
    </html>
  );
}
