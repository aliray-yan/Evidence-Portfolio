import { CaretDown } from "@phosphor-icons/react";
import { cn } from "@/lib/cn";
import { familyOf } from "@/lib/concerns";
import type { Concern, Recommendation } from "@/lib/types";

export function strengthLabel(concern: Concern): string {
  if (concern.status === "possible") return "Weak signal";
  return concern.confidence_level === "high" ? "Strong signal" : "Moderate signal";
}

interface FindingRowProps {
  concern: Concern;
  recommendations: Recommendation[];
  open: boolean;
  onToggle: () => void;
}

export function FindingRow({ concern, recommendations, open, onToggle }: FindingRowProps) {
  const { field } = familyOf(concern.label);
  const panelId = `finding-${concern.label}`;

  return (
    <li className={cn("overflow-hidden rounded-3xl transition-colors duration-200", open ? field : "bg-wash")}>
      <h3>
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-controls={panelId}
          className="flex min-h-16 w-full items-center gap-4 rounded-3xl px-5 py-3 text-left -outline-offset-4 sm:px-6"
        >
          <span aria-hidden className={cn("size-6 shrink-0 rounded-full border-4 border-ink", field)} />
          <span className="grow sm:flex sm:items-baseline sm:justify-between sm:gap-4">
            <span className="type-wide block text-lg sm:text-xl">{concern.display_name}</span>
            <span className="block text-sm sm:text-base">{strengthLabel(concern)}</span>
          </span>
          <CaretDown
            aria-hidden
            weight="bold"
            size={18}
            className={cn("shrink-0 transition-transform duration-200 print:hidden", open && "rotate-180")}
          />
        </button>
      </h3>
      <div id={panelId} className={cn("px-5 pb-6 sm:px-6 sm:pl-16", !open && "hidden print:block")}>
        <p className="max-w-[60ch] text-lg">{concern.explanation}</p>

        <div className="mt-5 flex items-center gap-3 text-sm font-semibold tabular-nums">
          <span>Score {concern.probability.toFixed(2)}</span>
          <span aria-hidden className="h-2.5 max-w-64 grow overflow-hidden rounded-full bg-ink/20">
            <span className="block h-full rounded-full bg-ink" style={{ width: `${concern.probability * 100}%` }} />
          </span>
          <span aria-hidden>1.00</span>
        </div>
        {concern.steady !== null && (
          <p className="mt-2 max-w-[60ch] text-sm">
            {concern.steady
              ? "The score held when the photo was mirrored and cropped."
              : "The score changed when the photo was mirrored and cropped, so give it less weight."}
          </p>
        )}

        {recommendations.length > 0 && (
          <div className="mt-6 space-y-4 border-t border-ink/25 pt-5">
            {recommendations.map((rec) => (
              <div key={rec.id}>
                <h4 className="font-semibold">{rec.title}</h4>
                <p className="mt-1 max-w-[62ch] leading-relaxed">{rec.text}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </li>
  );
}
