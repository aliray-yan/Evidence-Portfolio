import { FAMILIES } from "@/lib/concerns";
import { cn } from "@/lib/cn";

/** The four concern groups as pans of color corrector. */
export function ColorQuad() {
  return (
    <figure className="w-full max-w-xl justify-self-center lg:justify-self-end">
      <ul className="grid grid-cols-2 gap-3 rounded-[2.25rem] bg-ink p-4 sm:gap-5 sm:rounded-[3rem] sm:p-7">
        {FAMILIES.map((family, i) => (
          <li
            key={family.name}
            style={{ animationDelay: `${i * 90}ms` }}
            className={cn(
              "animate-settle flex aspect-square flex-col items-center justify-center rounded-full p-3 text-center",
              family.field
            )}
          >
            <h2 className="type-wide text-[clamp(0.8rem,4vw,1.05rem)] sm:text-2xl">{family.name}</h2>
            <p className="mt-1 max-w-[11ch] text-[0.8125rem] leading-snug sm:max-w-[14ch] sm:text-base">
              {family.concerns.join(", ")}
            </p>
          </li>
        ))}
      </ul>
      <figcaption className="mt-4 text-center text-sm">
        Each color marks one group of concerns, here and in your results.
      </figcaption>
    </figure>
  );
}
