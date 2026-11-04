// Thin line icons in the spirit of SF Symbols. Decorative unless given a label.
type Name =
  | "keyboard" | "check" | "mic" | "micSlash" | "list" | "xmark" | "arrowUp" | "chevronUpDown"
  | "checkCircle" | "exclamationCircle" | "doc" | "chevronLeft" | "chevronRight" | "person" | "clock";

const PATHS: Record<Name, string[]> = {
  keyboard: ["M3.5 7.5h17a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1h-17a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1z", "M6.5 11h.01M9.5 11h.01M12.5 11h.01M15.5 11h.01M18 11h.01M8 14.5h8"],
  check: ["M5.5 12.5l4.2 4.2L18.5 7.8"],
  mic: ["M12 3.5a3 3 0 0 0-3 3v5.5a3 3 0 0 0 6 0V6.5a3 3 0 0 0-3-3z", "M5.5 11.5a6.5 6.5 0 0 0 13 0", "M12 18v2.5"],
  micSlash: ["M12 3.5a3 3 0 0 0-3 3v5.5a3 3 0 0 0 6 0V6.5a3 3 0 0 0-3-3z", "M5.5 11.5a6.5 6.5 0 0 0 13 0", "M12 18v2.5", "M4 4l16 16"],
  list: ["M9 7h11M9 12h11M9 17h11", "M4.5 7h.01M4.5 12h.01M4.5 17h.01"],
  xmark: ["M6.5 6.5l11 11M17.5 6.5l-11 11"],
  arrowUp: ["M12 19V5.5", "M6 11.5l6-6 6 6"],
  chevronUpDown: ["M8.5 9.5L12 6l3.5 3.5", "M8.5 14.5L12 18l3.5-3.5"],
  checkCircle: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M8 12.3l2.7 2.7 5.3-5.6"],
  exclamationCircle: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M12 7.5v5.5", "M12 16.3h.01"],
  doc: ["M7 3.5h6.5L18 8v12a.5.5 0 0 1-.5.5h-10a.5.5 0 0 1-.5-.5v-16a.5.5 0 0 1 .5-.5z", "M13.5 3.5V8H18", "M9.5 12.5h5M9.5 15.5h5"],
  chevronLeft: ["M15 5.5L8.5 12l6.5 6.5"],
  chevronRight: ["M9.5 6l6 6-6 6"],
  person: ["M12 12a3.75 3.75 0 1 0 0-7.5 3.75 3.75 0 0 0 0 7.5z", "M4.5 20a7.5 7.5 0 0 1 15 0"],
  clock: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M12 7.5V12l3 2"],
};

export default function Icon({ name, size = 22, label }: { name: Name; size?: number; label?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
    >
      {PATHS[name].map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
