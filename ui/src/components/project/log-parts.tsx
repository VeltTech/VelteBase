import type { ReactNode } from "react";
import { Menu } from "@base-ui/react/menu";
import {
  DatabaseIcon,
  HardDrivesIcon,
  LightningIcon,
  LockKeyIcon,
  FolderIcon,
  GlobeIcon,
  PlugsIcon,
  BroadcastIcon,
} from "@phosphor-icons/react";
import { type LogEvent, valueFor } from "@/lib/log-explorer";

export function LogMenu({
  name,
  icon,
  children,
  className = "",
}: {
  name: string;
  icon: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger
        className={"log-tool " + className}
        aria-label={name}
        title={name}
      >
        {icon}
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={5} align="end" className="z-[70]">
          <Menu.Popup aria-label={name} className="log-actions">
            {children}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
export function LogSource({ row }: { row: LogEvent }) {
  const Icon = row.database
    ? DatabaseIcon
    : row.raw.service === "auth"
      ? LockKeyIcon
      : row.raw.service === "storage"
        ? FolderIcon
        : row.raw.service === "functions"
          ? LightningIcon
          : row.raw.service === "realtime"
            ? BroadcastIcon
            : row.raw.service === "supavisor"
              ? PlugsIcon
              : ["rest", "kong", "api-gw"].includes(row.raw.service)
                ? GlobeIcon
                : HardDrivesIcon;
  return (
    <span className="log-source" title={row.label}>
      <Icon aria-hidden size={15} />
      <span className="sr-only">{row.label}</span>
    </span>
  );
}
export function StatusCode({ row }: { row: LogEvent }) {
  const code = valueFor(row, "Status") || row.fields.get("Code");
  return (
    <span
      className="log-code"
      data-level={row.level}
      title={code ? (row.database ? "SQLSTATE " : "Status ") + code : row.level}
    >
      {code || row.level}
    </span>
  );
}
