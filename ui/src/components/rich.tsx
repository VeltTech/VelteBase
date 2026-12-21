import { Fragment } from "react";

/** Inline code for commands, paths and values inside a sentence. */
export function Code({ children }: { children: string }) {
  return (
    <code
      translate="no"
      className="rounded bg-muted px-1 py-0.5 text-[0.8125em] break-words text-foreground"
    >
      {children}
    </code>
  );
}

/** Renders a sentence, showing anything between backticks as code. */
export function Rich({ text }: { text: string }) {
  return (
    <>
      {text
        .split("`")
        .map((part, index) =>
          index % 2 ? (
            <Code key={index}>{part}</Code>
          ) : (
            <Fragment key={index}>{part}</Fragment>
          ),
        )}
    </>
  );
}
