import { ExampleFinding } from "@/components/landing/example-finding";
import { Hero } from "@/components/landing/hero";
import { ModelFacts } from "@/components/landing/model-facts";
import { buttonClass } from "@/components/ui/button";
import Link from "next/link";

export default function LandingPage() {
  return (
    <>
      <Hero />
      <ExampleFinding />
      <ModelFacts />
      <footer className="on-ink bg-ink text-white">
        <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-8 px-4 py-16 sm:px-8 md:flex-row md:items-center">
          <p className="type-wide max-w-[20ch] text-3xl leading-tight sm:text-4xl">
            Ready when the light is good
          </p>
          <Link href="/analyze" className={buttonClass("primary", "bg-white text-ink hover:bg-green")}>
            Check a photo
          </Link>
        </div>
      </footer>
    </>
  );
}
