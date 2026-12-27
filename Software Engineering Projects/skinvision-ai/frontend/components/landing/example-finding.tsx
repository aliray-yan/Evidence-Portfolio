"use client";

import { useState } from "react";
import { FindingRow } from "@/components/results/finding-row";
import type { Concern, Recommendation } from "@/lib/types";

const example: { concern: Concern; recommendations: Recommendation[] }[] = [
  {
    concern: {
      label: "redness",
      display_name: "Redness",
      probability: 0.82,
      confidence_level: "high",
      status: "detected",
      explanation: "The photo shows areas of redness.",
      steady: true,
      attention: null,
    },
    recommendations: [
      {
        id: "redness-fragrance-free",
        concern: "redness",
        title: "Use fragrance-free, gentle products",
        text: "Fragrance-free skincare and avoiding known irritants (harsh scrubs, very hot water) may help reduce visible redness.",
        priority: "general",
        source_type: "educational",
      },
    ],
  },
  {
    concern: {
      label: "visible_pores",
      display_name: "Visible pores",
      probability: 0.41,
      confidence_level: "low",
      status: "possible",
      explanation: "The photo may show visible or enlarged pores, but the signal is weak.",
      steady: false,
      attention: null,
    },
    recommendations: [
      {
        id: "pores-gentle-sunscreen",
        concern: "visible_pores",
        title: "Gentle cleansing and daily sunscreen",
        text: "Gentle cleansing, regular sunscreen use, and avoiding harsh scrubbing may help pores look less prominent over time.",
        priority: "general",
        source_type: "educational",
      },
    ],
  },
];

export function ExampleFinding() {
  const [open, setOpen] = useState<string | null>("redness");

  return (
    <section className="mx-auto grid max-w-7xl gap-10 px-4 py-20 sm:px-8 lg:grid-cols-[1fr_1.35fr] lg:gap-16 lg:py-28">
      <div>
        <h2 className="type-wide text-3xl sm:text-5xl">Every result comes with its doubts</h2>
        <div className="mt-6 max-w-[52ch] space-y-4 text-lg leading-relaxed text-ink-soft">
          <p>
            Each photo is scored three times: as it is, mirrored, and cropped closer. If the score
            moves, the result says so.
          </p>
          <p>
            For anything it flags, your photo dims except for the area that drove the score, so you
            can judge whether the model was looking at your skin or at a shadow.
          </p>
        </div>
      </div>
      <div>
        <p className="mb-3 text-sm text-ink-soft">Example result, not from a real photo</p>
        <ul className="space-y-2">
          {example.map(({ concern, recommendations }) => (
            <FindingRow
              key={concern.label}
              concern={concern}
              recommendations={recommendations}
              open={open === concern.label}
              onToggle={() => setOpen(open === concern.label ? null : concern.label)}
            />
          ))}
        </ul>
      </div>
    </section>
  );
}
