import Link from "next/link";
import { buttonClass } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-7xl px-4 py-24 sm:px-8">
      <h1 className="type-wide text-4xl">This page doesn&apos;t exist</h1>
      <p className="mt-4 mb-8 text-lg text-ink-soft">The link may be old or mistyped.</p>
      <Link href="/" className={buttonClass()}>
        Go to the start page
      </Link>
    </div>
  );
}
