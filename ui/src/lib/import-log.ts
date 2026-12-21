/** One line of an import's log, split into the parts a reader looks for. */
export type LogEntry = {
  /** A table or bucket that was copied, a result, or a plain remark. */
  kind: "copied" | "good" | "note";
  /** What was done, when the line names a thing it was done to. */
  verb?: string;
  /** The table, bucket, extension or project the line is about. */
  name?: string;
  /** A count, shown at the end of the line. */
  amount?: string;
  /** The line in plain words, without the quoting the importer adds. */
  text: string;
};

const number = (digits: string) =>
  Number(digits.replaceAll(",", "")).toLocaleString("en");

const SHAPES: [RegExp, (found: string[]) => Omit<LogEntry, "text">][] = [
  [
    /^Copied '(.+)' \(([\d,]+) rows?\)$/,
    ([name, rows]) => ({
      kind: "copied",
      verb: "Copied",
      name,
      amount: number(rows) + (number(rows) === "1" ? " row" : " rows"),
    }),
  ],
  [
    /^Turned on the '(.+)' extension$/,
    ([name]) => ({ kind: "note", verb: "Turned on the extension", name }),
  ],
  [
    /^Copying and checking '(.+)'$/,
    ([name]) => ({ kind: "note", verb: "Copying the bucket", name }),
  ],
  [
    /^(.+): ([\d,]+) of ([\d,]+) files$/,
    ([name, done, total]) => ({
      kind: done === total ? "copied" : "note",
      verb: done === total ? "Copied" : "Copying",
      name,
      amount: number(done) + " of " + number(total) + " files",
    }),
  ],
  [
    /^(.+): no files$/,
    ([name]) => ({ kind: "copied", verb: "Copied", name, amount: "No files" }),
  ],
  [
    /^Destination: '(.+)' \(([0-9a-f]+)\)$/,
    ([name]) => ({ kind: "note", verb: "Copying into", name }),
  ],
  [
    /^Source: (\S+) via (.+?)(?::5432)?$/,
    ([name]) => ({ kind: "note", verb: "Reading from", name }),
  ],
];

export function readLine(line: string): LogEntry {
  for (const [shape, read] of SHAPES) {
    const found = shape.exec(line);
    if (found)
      return { ...read(found.slice(1)), text: line.replaceAll("'", "") };
  }
  return {
    kind: /committed|verified|compared\.$/i.test(line) ? "good" : "note",
    // The importer quotes names so an odd one cannot pass for its own words.
    text: line.replace(/'([^']+)'/g, "$1").replace(/\.\.\.$/, "…"),
  };
}
