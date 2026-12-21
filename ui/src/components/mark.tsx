import { cn } from "@/lib/utils";

/** The Velte mark: a green tile with a dark V, the same drawing as the icon
    in the browser tab and at the top left of the project tools. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 32 32"
      className={cn("size-7 shrink-0", className)}
    >
      <rect width="32" height="32" rx="7" fill="#3ecf8e" />
      <path
        d="M9.5 9.5 16 23l6.5-13.5"
        fill="none"
        stroke="#0b1f16"
        strokeWidth="3.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
