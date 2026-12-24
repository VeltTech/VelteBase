"use client";

import type { ReactNode } from "react";
import { useLinkStatus } from "next/link";
import { Spinner } from "@/components/bits";

/** Track the actual navigation, including keyboard activation and cancellation. */
export function PendingIcon({
  children = null,
  className,
}: {
  children?: ReactNode;
  className?: string;
}) {
  const { pending } = useLinkStatus();
  return pending ? <Spinner className={className} /> : children;
}
