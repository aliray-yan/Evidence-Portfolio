import { Check, X } from "@phosphor-icons/react";
import { cn } from "@/lib/cn";
import type { ImageQuality } from "@/lib/types";

const TIPS = [
  { title: "Face the camera straight on", text: "Your whole face in the frame, and only yours." },
  { title: "Move close", text: "Your face should fill most of the photo." },
  { title: "Hold still", text: "Fine detail disappears when a photo is even slightly out of focus." },
  { title: "Find even light", text: "Facing a window works well. Avoid flash and filters." },
];

/** Tips before the analysis; after a photo is turned down, what to fix. */
export function PhotoChecks({ quality }: { quality: ImageQuality | null }) {
  if (!quality) {
    return (
      <section>
        <h2 className="type-wide text-xl">What makes a good photo</h2>
        <dl className="mt-4 divide-y divide-line border-y border-line">
          {TIPS.map((tip) => (
            <div key={tip.title} className="py-3.5">
              <dt className="font-semibold">{tip.title}</dt>
              <dd className="mt-0.5 text-ink-soft">{tip.text}</dd>
            </div>
          ))}
        </dl>
      </section>
    );
  }

  // Without a face, the other three were never measured.
  const checks = quality.face_count === 0 ? quality.checks.filter((c) => c.code === "face") : quality.checks;

  return (
    <section role="alert">
      <h2 className="type-wide text-xl">This photo needs another try</h2>
      <ul className="mt-3 space-y-2 text-lg">
        {quality.warnings.map((warning) => (
          <li key={warning.code}>{warning.message}</li>
        ))}
      </ul>
      <ul className="mt-6 divide-y divide-line border-y border-line">
        {checks.map((check) => (
          <li key={check.code} className="flex items-center gap-3 py-3">
            <span
              className={cn(
                "flex size-7 shrink-0 items-center justify-center rounded-full",
                check.passed ? "bg-green" : "bg-alert text-white"
              )}
            >
              {check.passed ? <Check size={16} weight="bold" aria-hidden /> : <X size={16} weight="bold" aria-hidden />}
            </span>
            {check.label}
            <span className="ml-auto text-sm text-ink-soft">{check.passed ? "Passed" : "Not met"}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
