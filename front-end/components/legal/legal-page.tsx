import Link from "next/link";

export type LegalSection = { title: string; paragraphs: string[] };

export function LegalPage({
  title,
  introduction,
  sections,
}: {
  title: string;
  introduction: string;
  sections: LegalSection[];
}) {
  return (
    <main className="min-h-[70dvh] bg-[#080c0d] px-6 py-16 text-white sm:py-24">
      <article className="mx-auto max-w-3xl">
        <Link
          href="/"
          className="inline-flex min-h-11 items-center text-sm text-[#45f0d0] hover:underline focus-visible:outline-2 focus-visible:outline-offset-4"
        >
          ← Back to CineBox
        </Link>
        <p className="mt-8 text-xs font-semibold uppercase tracking-widest text-[#45f0d0]">
          CineBox / Legal
        </p>
        <h1 className="mt-3 text-4xl font-semibold tracking-tight sm:text-5xl">{title}</h1>
        <p className="mt-4 text-sm text-white/55">Draft updated October 30, 2026</p>
        <p className="mt-6 text-base leading-8 text-white/75">{introduction}</p>
        <aside className="mt-8 rounded-xl border border-white/15 bg-white/5 p-5 text-sm leading-7 text-white/65">
          Draft for review. Operator and contact details, provider arrangements, and data retention
          information must be confirmed before this document is finalized.
        </aside>
        <div className="mt-10 space-y-9">
          {sections.map((section, index) => (
            <section key={section.title} aria-labelledby={`section-${index + 1}`}>
              <h2 id={`section-${index + 1}`} className="text-xl font-semibold tracking-tight">
                {index + 1}. {section.title}
              </h2>
              {section.paragraphs.map((paragraph) => (
                <p key={paragraph} className="mt-3 text-base leading-8 text-white/70">
                  {paragraph}
                </p>
              ))}
            </section>
          ))}
        </div>
        <nav
          aria-label="Related legal documents"
          className="mt-12 flex flex-wrap gap-6 border-t border-white/10 pt-6 text-sm text-[#45f0d0]"
        >
          <Link href="/terms" className="inline-flex min-h-11 items-center hover:underline">
            Terms of Service
          </Link>
          <Link href="/privacy" className="inline-flex min-h-11 items-center hover:underline">
            Privacy Policy
          </Link>
        </nav>
      </article>
    </main>
  );
}
