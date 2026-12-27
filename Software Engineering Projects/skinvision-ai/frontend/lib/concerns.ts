import type { ConcernLabel } from "./types";

export interface ConcernFamily {
  name: string;
  labels: ConcernLabel[];
  /** What the landing page lists. Leaves out acne scarring, which the
   * current classifier never learned to recognize (docs/model_card.md). */
  concerns: string[];
  /** Tailwind class for filled areas. */
  field: string;
  /** Same color for canvas drawing, which can't read CSS classes. */
  rgb: [number, number, number];
}

export const FAMILIES: ConcernFamily[] = [
  {
    name: "Inflammation",
    labels: ["acne", "redness"],
    concerns: ["acne", "redness"],
    field: "bg-green",
    rgb: [134, 211, 162],
  },
  {
    name: "Pores",
    labels: ["blackheads", "whiteheads", "visible_pores"],
    concerns: ["blackheads", "whiteheads", "visible pores"],
    field: "bg-yellow",
    rgb: [245, 212, 78],
  },
  {
    name: "Tone",
    labels: ["dark_spots", "pigmentation"],
    concerns: ["dark spots", "pigmentation"],
    field: "bg-peach",
    rgb: [255, 171, 132],
  },
  {
    name: "Texture",
    labels: ["wrinkles", "acne_scars"],
    concerns: ["fine lines", "wrinkles"],
    field: "bg-lavender",
    rgb: [185, 169, 243],
  },
];

export function familyOf(label: ConcernLabel): ConcernFamily {
  return FAMILIES.find((family) => family.labels.includes(label)) ?? FAMILIES[0];
}
