import type { Metadata } from "next";

export const metadata: Metadata = { title: "Your results", robots: { index: false } };

export default function ResultsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
