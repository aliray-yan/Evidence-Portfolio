import type { ReactNode } from "react";

function Row({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-t-4 border-ink py-4">
      <h3 className="text-xl font-extrabold">{title}</h3>
      <div className="mt-1.5 max-w-[72ch] space-y-2 text-[1.0625rem] leading-normal">{children}</div>
    </div>
  );
}

/** Laid out like the "Drug Facts" panel on a medicine carton. */
export function ModelFacts() {
  return (
    <section id="model-facts" className="scroll-mt-4 bg-yellow px-4 py-20 sm:px-8 lg:py-28">
      <div className="type-narrow mx-auto max-w-4xl border-4 border-ink bg-white px-5 pt-4 pb-2 sm:px-8 sm:pt-6">
        <h2 className="pb-3 text-5xl leading-none font-black tracking-tight sm:text-7xl">Model Facts</h2>

        <div className="border-t-[12px] border-ink py-4">
          <table className="w-full text-left align-top text-[1.0625rem] leading-normal">
            <thead>
              <tr className="text-xl">
                <th className="pr-4 pb-1.5 font-extrabold">Active models</th>
                <th className="pb-1.5 font-extrabold">Purpose</th>
              </tr>
            </thead>
            <tbody className="align-top">
              <tr>
                <td className="py-1 pr-4">EfficientNet-B0, trained on 4,233 images</td>
                <td className="py-1">Scores your photo for eight visible concerns</td>
              </tr>
              <tr>
                <td className="py-1 pr-4">YOLOv8n (experimental)</td>
                <td className="py-1">
                  Outlines individual spots. It misses many: its validation score is 0.148 out of 1
                  (mAP50)
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <Row title="Use">
          <p>For general, educational information about what is visible in a photo of your face.</p>
        </Row>

        <Row title="Warnings">
          <p>
            <strong>Not a medical diagnosis.</strong> The models can miss things and can flag things
            that aren&apos;t there. A score says how closely your photo matches the training images,
            not how likely you are to have a condition.
          </p>
          <p>
            <strong>Does not check for acne scarring.</strong> The model was meant to, but it never
            learned to recognize it, so the app leaves it out.
          </p>
          <p>
            <strong>Not tested across skin tones.</strong> No one has yet measured whether results
            are equally accurate on lighter and darker skin.
          </p>
          <p>
            <strong>See a dermatologist or another qualified professional</strong> about anything
            painful, spreading quickly or worrying you, whatever the result here says.
          </p>
        </Row>

        <Row title="Directions">
          <p>
            Face the camera straight on, in daylight or even indoor light. Take off glasses, skip
            filters, and hold still. One person per photo.
          </p>
        </Row>

        <Row title="Your photo">
          <p>
            Your browser shrinks the photo and removes its location and other metadata before
            sending it. The server analyzes it in memory, never writes it to disk, and passes it to
            no one. Closing or refreshing the page clears your results.
          </p>
        </Row>
      </div>
    </section>
  );
}
