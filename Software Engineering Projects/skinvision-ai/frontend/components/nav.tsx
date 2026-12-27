import Link from "next/link";

export function Nav() {
  return (
    <header className="bg-ink text-white on-ink print:hidden">
      <div className="mx-auto flex min-h-14 max-w-7xl items-center justify-between gap-4 px-4 sm:px-8">
        <Link href="/" className="type-wide py-3 whitespace-nowrap sm:text-lg">
          SkinVision AI
        </Link>
        <nav className="flex items-center gap-4 text-sm whitespace-nowrap sm:gap-8">
          <span className="hidden text-white/75 md:inline">For information only, not a medical diagnosis</span>
          <Link href="/#model-facts" className="hidden py-3 underline-offset-4 hover:underline min-[23rem]:inline">
            Model facts
          </Link>
          <Link href="/analyze" className="py-3 font-semibold underline-offset-4 hover:underline">
            Check a photo
          </Link>
        </nav>
      </div>
    </header>
  );
}
