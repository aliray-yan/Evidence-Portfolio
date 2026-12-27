"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { FilePdf, Info } from "@phosphor-icons/react";
import { useAnalysis } from "@/lib/analysis-store";
import { familyOf } from "@/lib/concerns";
import { FindingRow } from "@/components/results/finding-row";
import { PhotoView } from "@/components/results/photo-view";
import { Button } from "@/components/ui/button";
import type { ConcernLabel } from "@/lib/types";

const FULL_REGION = { x: 0, y: 0, width: 1, height: 1 };

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

export default function ResultsPage() {
  const router = useRouter();
  const { result, photo, reset } = useAnalysis();

  useEffect(() => {
    if (!result || !photo) router.replace("/analyze");
  }, [result, photo, router]);

  const flagged = useMemo(
    () =>
      (result?.concerns ?? [])
        .filter((c) => c.status !== "not_detected")
        .sort((a, b) => b.probability - a.probability),
    [result]
  );
  // undefined until the visitor picks something: the strongest finding starts open.
  const [picked, setPicked] = useState<ConcernLabel | null | undefined>(undefined);
  const [showSpots, setShowSpots] = useState(false);

  if (!result || !photo) return null;

  const openLabel = picked === undefined ? flagged[0]?.label : picked;
  const selected = flagged.find((c) => c.label === openLabel);
  const unflagged = result.concerns.filter((c) => c.status === "not_detected");
  const professional = result.recommendations.find((r) => r.priority === "professional_evaluation");
  const isPlaceholder = result.model_status.classifier !== "trained";

  return (
    <div className="mx-auto grid max-w-7xl gap-x-14 px-4 pt-4 pb-20 sm:px-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] lg:pt-12 print:block">
      <div className="sticky top-0 z-10 -mx-4 self-start bg-white px-4 py-3 [--photo-height:36svh] sm:-mx-8 sm:px-8 lg:top-6 lg:mx-0 lg:p-0 lg:[--photo-height:calc(100svh-10rem)] print:static print:[--photo-height:9cm]">
        <PhotoView
          imageUrl={photo.url}
          photoAspect={photo.width / photo.height}
          region={result.analyzed_region ?? FULL_REGION}
          attention={selected?.attention ?? null}
          color={familyOf(selected?.label ?? "acne").rgb}
          detections={showSpots ? result.detections : []}
          alt={
            selected?.attention
              ? `Your photo, dimmed except for the area behind the ${selected.display_name.toLowerCase()} score`
              : "The part of your photo that was analyzed"
          }
        />
        <p className="mt-3 hidden text-center text-sm text-ink-soft lg:block">
          {selected?.attention
            ? `The bright area is what drove the ${selected.display_name.toLowerCase()} score.`
            : "This is the part of your photo that was analyzed."}
        </p>
        {result.detections.length > 0 && (
          <label className="mt-2 flex min-h-11 items-center justify-center gap-2.5 text-sm print:hidden">
            <input
              type="checkbox"
              checked={showSpots}
              onChange={(e) => setShowSpots(e.target.checked)}
              className="size-5 accent-ink"
            />
            Outline {plural(result.detections.length, "spot")} (experimental, often wrong)
          </label>
        )}
      </div>

      <div className="pt-6 lg:pt-0">
        <h1 className="type-wide text-3xl sm:text-5xl">
          {flagged.length > 0
            ? `${flagged.length} of ${result.concerns.length} concerns flagged`
            : "Nothing was flagged"}
        </h1>
        <p className="mt-4 max-w-[60ch] text-lg text-ink-soft">
          {flagged.length > 0
            ? "These are visual matches found by a model that can be wrong. They are not a medical diagnosis."
            : `None of the ${result.concerns.length} concerns stood out in this photo. The model can miss things, so this is not a medical all-clear.`}
        </p>

        {isPlaceholder && (
          <p className="mt-6 flex gap-3 rounded-3xl bg-alert-wash px-5 py-4 text-alert">
            <Info size={22} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
            The trained model isn&apos;t available right now. These results come from simple color and
            texture rules and are much less reliable.
          </p>
        )}

        {flagged.length > 0 && (
          <ul className="mt-8 space-y-2">
            {flagged.map((concern) => (
              <FindingRow
                key={concern.label}
                concern={concern}
                recommendations={result.recommendations.filter(
                  (r) => r.concern === concern.label && r.priority === "general"
                )}
                open={concern.label === openLabel}
                onToggle={() => setPicked(concern.label === openLabel ? null : concern.label)}
              />
            ))}
          </ul>
        )}

        {professional && (
          <section className="on-ink mt-8 rounded-3xl bg-ink px-5 py-6 text-white sm:px-6">
            <h2 className="type-wide text-xl">{professional.title}</h2>
            <p className="mt-2 max-w-[62ch] leading-relaxed">{professional.text}</p>
          </section>
        )}

        {unflagged.length > 0 && (
          <section className="mt-10">
            <h2 className="type-wide text-xl">Not flagged</h2>
            <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-ink-soft">
              {unflagged.map((concern) => (
                <li key={concern.label} className="flex items-center gap-2">
                  <span aria-hidden className={`size-3 rounded-full ${familyOf(concern.label).field}`} />
                  {concern.display_name}
                </li>
              ))}
            </ul>
          </section>
        )}

        <p className="mt-10 max-w-[65ch] border-t border-line pt-6 text-ink-soft">
          See a dermatologist or another qualified professional about anything painful, spreading
          quickly or worrying you, whatever the result here says.
        </p>

        <div className="mt-8 flex flex-wrap items-center gap-3 print:hidden">
          <Button
            onClick={() => {
              reset();
              router.push("/analyze");
            }}
          >
            Check another photo
          </Button>
          <Button variant="outline" onClick={() => window.print()}>
            <FilePdf size={20} weight="bold" aria-hidden /> Print or save as PDF
          </Button>
        </div>
        <p className="mt-4 text-sm text-ink-soft print:hidden">
          Nothing here is saved. Refreshing or closing the page clears it.
        </p>
      </div>
    </div>
  );
}
