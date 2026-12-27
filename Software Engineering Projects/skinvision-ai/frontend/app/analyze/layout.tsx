import type { Metadata } from "next";

export const metadata: Metadata = { title: "Check a photo" };

export default function AnalyzeLayout({ children }: { children: React.ReactNode }) {
  return children;
}
