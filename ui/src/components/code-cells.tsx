"use client";

const CELLS = [0, 1, 2, 3, 4, 5];

/** Six places for a six-digit code. One ordinary text field lies over them,
    so pasting, a password manager and a screen reader all work as usual. */
export function CodeCells({
  id,
  label,
  value,
  onChange,
  onComplete,
  busy = false,
  autoFocus = false,
  describedBy,
  shaking = false,
  onShakeEnd,
}: {
  id: string;
  /** Read out for the field. The boxes themselves are only a picture. */
  label: string;
  value: string;
  onChange: (digits: string) => void;
  /** Called once with the code when its sixth digit arrives. */
  onComplete: (digits: string) => void;
  busy?: boolean;
  autoFocus?: boolean;
  /** The id of the message that says what was wrong, when there is one. */
  describedBy?: string;
  shaking?: boolean;
  onShakeEnd?: () => void;
}) {
  return (
    <div
      className="code-cells"
      data-shake={shaking ? "" : undefined}
      onAnimationEnd={onShakeEnd}
    >
      {CELLS.map((cell) => (
        <span
          key={cell}
          aria-hidden
          className="code-cell"
          data-on={!busy && cell === Math.min(value.length, 5) ? "" : undefined}
          data-caret={value.length === cell ? "" : undefined}
        >
          {value[cell] ? <b>{value[cell]}</b> : null}
        </span>
      ))}
      <label htmlFor={id} className="sr-only">
        {label}
      </label>
      <input
        id={id}
        name={id}
        inputMode="numeric"
        autoComplete="one-time-code"
        autoFocus={autoFocus}
        spellCheck={false}
        value={value}
        readOnly={busy}
        aria-invalid={describedBy ? true : undefined}
        aria-describedby={describedBy}
        onChange={(event) => {
          const next = event.target.value.replace(/\D/g, "").slice(0, 6);
          if (next === value) return;
          onChange(next);
          if (next.length === 6) onComplete(next);
        }}
      />
    </div>
  );
}
