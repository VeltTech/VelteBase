"use client";
import { useLayoutEffect, useRef, type MouseEvent } from "react";
import { Menu } from "@base-ui/react/menu";
import {
  ArrowDownIcon,
  ArrowUpIcon,
  ArrowsDownUpIcon,
  CheckIcon,
  SlidersHorizontalIcon,
} from "@phosphor-icons/react";
import {
  type Order,
  type LogEvent,
  type Column,
  columns,
  valueFor,
} from "@/lib/log-explorer";
import { logTime } from "@/lib/log-entry";
import { LogMenu, LogSource, StatusCode } from "./log-parts";

const dateFormat = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  year: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});
export const standardColumns: Column[] = [
  "Date",
  "Log type",
  "Status",
  "Event message",
];
export const orderOptions: [string, Order][] = [
  ["Newest first", { by: "Date", descending: true }],
  ["Oldest first", { by: "Date", descending: false }],
  ["Errors first", { by: "Level", descending: true }],
  ["Log type", { by: "Log type", descending: false }],
  ["Status code", { by: "Status", descending: true }],
  ["Method", { by: "Method", descending: false }],
  ["Pathname", { by: "Pathname", descending: false }],
  ["User", { by: "User", descending: false }],
  ["Event message", { by: "Event message", descending: false }],
];

export function OrderMenus({
  order,
  orderBy,
  visible,
  setVisible,
}: {
  order: Order;
  orderBy: (order: Order) => void;
  visible: Column[];
  setVisible: (cols: Column[]) => void;
}) {
  const current =
    orderOptions.find(
      ([, o]) => o.by === order.by && o.descending === order.descending,
    )?.[0] ?? order.by;
  return (
    <>
      <LogMenu
        name={"Sort logs · " + current}
        className="sort-logs"
        icon={
          <>
            <ArrowsDownUpIcon aria-hidden />
            <span>{current}</span>
          </>
        }
      >
        {orderOptions.map(([name, o]) => (
          <Menu.Item key={name} onClick={() => orderBy(o)}>
            <span className="w-4">
              {o.by === order.by && o.descending === order.descending && (
                <CheckIcon aria-hidden />
              )}
            </span>
            {name}
          </Menu.Item>
        ))}
      </LogMenu>
      <LogMenu name="Columns" icon={<SlidersHorizontalIcon aria-hidden />}>
        {columns.map((col) => (
          <Menu.CheckboxItem
            key={col}
            checked={visible.includes(col)}
            disabled={col === "Event message"}
            closeOnClick={false}
            onCheckedChange={(enabled) =>
              setVisible(
                columns.filter((c) =>
                  c === col ? enabled : visible.includes(c),
                ),
              )
            }
          >
            <span className="w-4">
              <Menu.CheckboxItemIndicator>
                <CheckIcon aria-hidden />
              </Menu.CheckboxItemIndicator>
            </span>
            {col}
          </Menu.CheckboxItem>
        ))}
        <Menu.Separator />
        <Menu.Item onClick={() => setVisible(standardColumns)}>
          Reset columns
        </Menu.Item>
      </LogMenu>
    </>
  );
}

function Cell({ row, col }: { row: LogEvent; col: Column }) {
  if (col === "Date")
    return (
      <time
        dateTime={row.raw.at}
        title={logTime.format(row.instant) + " · " + row.raw.at}
      >
        {dateFormat.format(row.instant).replace(",", "")}
      </time>
    );
  if (col === "Log type")
    return (
      <span className="table-source">
        <LogSource row={row} />
        <span aria-hidden>{row.label}</span>
      </span>
    );
  if (col === "Status") return <StatusCode row={row} />;
  const value = valueFor(row, col);
  return (
    <span title={value} className="log-cell">
      {value || "—"}
    </span>
  );
}

export function LogTable({
  rows,
  visible,
  order,
  onOrder,
  selected,
  active,
  choose,
  waiting,
  following,
}: {
  rows: LogEvent[];
  visible: Column[];
  order: Order;
  onOrder: (order: Order) => void;
  selected: LogEvent[];
  active?: LogEvent;
  choose: (row: LogEvent, extend?: boolean, toggle?: boolean) => void;
  waiting: boolean;
  following: boolean;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const previousRows = useRef(rows);
  useLayoutEffect(() => {
    const region = scroll.current;
    if (!region) return;
    const changed = previousRows.current !== rows;
    previousRows.current = rows;
    if (!active) {
      if (changed || following)
        region.scrollTop =
          following && order.by === "Date" && !order.descending
            ? region.scrollHeight
            : 0;
      return;
    }
    const current = region.querySelector("tr[data-current=true]");
    if (!current) return;
    const keepVisible = () => {
      const bounds = region.getBoundingClientRect();
      const box = current.getBoundingClientRect();
      const header = region.querySelector("thead")?.offsetHeight ?? 0;
      if (box.top < bounds.top + header)
        region.scrollTop += box.top - bounds.top - header;
      else if (box.bottom > bounds.bottom)
        region.scrollTop += box.bottom - bounds.bottom + 4;
    };
    keepVisible();
    const observer = new ResizeObserver(keepVisible);
    observer.observe(region);
    return () => observer.disconnect();
  }, [active, rows, following, order]);
  function sort(by: Order["by"]) {
    onOrder({
      by,
      descending:
        by === order.by
          ? !order.descending
          : ["Date", "Level", "Status"].includes(by),
    });
  }
  function head(name: Order["by"]) {
    const sorted = order.by === name;
    return (
      <th
        key={name}
        data-col={name}
        scope="col"
        aria-sort={
          sorted ? (order.descending ? "descending" : "ascending") : "none"
        }
      >
        <button
          type="button"
          title={"Sort by " + name}
          aria-label={"Sort by " + name}
          onClick={() => sort(name)}
        >
          {name === "Level" ? <span className="sr-only">Level</span> : name}
          {sorted ? (
            order.descending ? (
              <ArrowDownIcon aria-hidden />
            ) : (
              <ArrowUpIcon aria-hidden />
            )
          ) : (
            <ArrowsDownUpIcon aria-hidden className="sort-fade" />
          )}
        </button>
      </th>
    );
  }
  function click(row: LogEvent, e: MouseEvent) {
    if (e.currentTarget.tagName === "TR")
      e.currentTarget
        .querySelector<HTMLButtonElement>(".log-message")
        ?.focus({ preventScroll: true });
    choose(row, e.shiftKey, e.ctrlKey || e.metaKey);
  }
  return (
    <div className="log-scroll" ref={scroll}>
      <table aria-label="Log entries" aria-busy={waiting} className="log-table">
        <thead>
          <tr>
            {head("Level")}
            {visible.map(head)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr
              key={row.id}
              data-level={row.level}
              data-selected={selected.includes(row)}
              data-current={row === active}
              onClick={(e) => click(row, e)}
            >
              <td className="log-pick">
                <input
                  type="checkbox"
                  aria-label={"Select log " + (i + 1)}
                  checked={selected.includes(row)}
                  readOnly
                  onClick={(e) => {
                    e.stopPropagation();
                    choose(row, e.shiftKey, true);
                  }}
                />
                <span aria-label={row.level} title={row.level} />
              </td>
              {visible.map((col) => (
                <td key={col} data-col={col}>
                  {col === "Event message" ? (
                    <button
                      type="button"
                      className="log-message"
                      aria-expanded={row === active}
                      aria-label={row.label + " · " + row.message}
                      data-row={i}
                      title={row.message}
                      onClick={(e) => {
                        e.stopPropagation();
                        click(row, e);
                      }}
                    >
                      {row.message}
                    </button>
                  ) : (
                    <Cell col={col} row={row} />
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
