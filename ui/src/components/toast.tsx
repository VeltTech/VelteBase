"use client";

import {
  createContext,
  use,
  useCallback,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { CheckCircleIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { cn } from "@/lib/utils";

type ToastTone = "ok" | "bad";
interface Toast {
  id: number;
  message: string;
  tone: ToastTone;
}

const ToastContext = createContext<(message: string, tone?: ToastTone) => void>(
  () => {},
);

/** Briefly confirm something the person just did. */
export const useToast = () => use(ToastContext);

// Written by hand rather than with a toast library: the console's security
// policy forbids the inline styles those libraries inject.
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const counter = useRef(0);

  const notify = useCallback((message: string, tone: ToastTone = "ok") => {
    const id = ++counter.current;
    setToasts((current) => [...current.slice(-2), { id, message, tone }]);
    window.setTimeout(
      () => setToasts((current) => current.filter((toast) => toast.id !== id)),
      tone === "bad" ? 7000 : 4000,
    );
  }, []);

  return (
    <ToastContext value={notify}>
      {children}
      <div
        role="status"
        aria-live="polite"
        data-toasts=""
        className="pointer-events-none fixed inset-x-0 bottom-0 z-[60] flex flex-col items-center gap-2 p-4 pb-[max(1rem,env(safe-area-inset-bottom))] sm:items-end"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={cn(
              "pointer-events-auto flex max-w-sm items-start gap-2.5 rounded-lg border bg-popover px-4 py-3 text-sm font-medium text-popover-foreground shadow-[0_12px_32px_-12px_rgb(0_0_0/0.5)]",
              "transition-[opacity,translate] duration-200 ease-out starting:translate-y-2 starting:opacity-0",
            )}
          >
            {toast.tone === "ok" ? (
              <CheckCircleIcon
                weight="fill"
                aria-hidden
                className="mt-0.5 size-4 shrink-0 text-ok"
              />
            ) : (
              <WarningCircleIcon
                weight="fill"
                aria-hidden
                className="mt-0.5 size-4 shrink-0 text-bad"
              />
            )}
            <span>{toast.message}</span>
          </div>
        ))}
      </div>
    </ToastContext>
  );
}
