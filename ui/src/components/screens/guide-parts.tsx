import { type ReactNode } from "react";

/** The building blocks the Guide's sections are written with. */

export function P({ children }: { children: ReactNode }) {
  return <p className="mt-4 leading-relaxed first:mt-0">{children}</p>;
}

/** A heading for a part of a long section. */
export function Part({ children }: { children: ReactNode }) {
  return <h3 className="mt-9 text-[1.0625rem] font-medium">{children}</h3>;
}

/**
 * A numbered list, used only where the order really matters. `under` says
 * the list sits below a Part, so its titles are one heading level lower.
 */
export function Walk({
  items,
  under,
}: {
  items: { title: string; body: ReactNode }[];
  under?: boolean;
}) {
  const Title = under ? "h4" : "h3";
  return (
    <ol className="mt-5 flex flex-col gap-4">
      {items.map((item, index) => (
        <li key={item.title} className="flex gap-4">
          <span
            aria-hidden
            className="flex size-7 shrink-0 items-center justify-center rounded-full bg-accent font-mono text-[0.8125rem] font-medium text-accent-foreground tabular-nums"
          >
            {index + 1}
          </span>
          <div className="min-w-0 pt-0.5">
            <Title className="text-base font-semibold">{item.title}</Title>
            <p className="mt-1 leading-relaxed text-muted-foreground">
              {item.body}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}

/** A term and what it means, side by side on wide screens. */
export function Terms({
  items,
}: {
  items: { term: ReactNode; meaning: ReactNode }[];
}) {
  return (
    <dl className="mt-5 divide-y rounded-lg border bg-card px-5">
      {items.map((item, index) => (
        <div
          key={index}
          className="grid grid-cols-1 gap-x-6 gap-y-1 py-3.5 sm:grid-cols-[11rem_minmax(0,1fr)]"
        >
          <dt className="text-[0.9375rem] font-semibold">{item.term}</dt>
          <dd className="text-[0.9375rem] leading-relaxed text-muted-foreground">
            {item.meaning}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Bullets({ items }: { items: ReactNode[] }) {
  return (
    <ul className="mt-4 flex list-disc flex-col gap-2 pl-5 leading-relaxed marker:text-muted-foreground/60">
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  );
}
