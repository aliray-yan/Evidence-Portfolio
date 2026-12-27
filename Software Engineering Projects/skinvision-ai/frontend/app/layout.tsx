import type { Metadata, Viewport } from "next";
import { Archivo } from "next/font/google";
import { AnalysisProvider } from "@/lib/analysis-store";
import { Nav } from "@/components/nav";
import "./globals.css";

const archivo = Archivo({
  subsets: ["latin"],
  axes: ["wdth"],
  variable: "--font-archivo",
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: "SkinVision AI: check a photo for eight skin concerns", template: "%s | SkinVision AI" },
  description:
    "Check a photo of your face for eight visible skin concerns. See where the model looked, how strong each signal is, and general skincare guidance. Not a medical diagnosis.",
};

export const viewport: Viewport = { themeColor: "#16201c" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={archivo.variable} data-scroll-behavior="smooth">
      <body className="min-h-screen antialiased">
        <a
          href="#main"
          className="sr-only z-50 rounded-full bg-white px-5 py-3 font-semibold focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
        >
          Skip to content
        </a>
        <AnalysisProvider>
          <Nav />
          <main id="main">{children}</main>
        </AnalysisProvider>
      </body>
    </html>
  );
}
