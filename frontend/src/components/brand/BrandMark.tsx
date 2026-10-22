import { cn } from "@/lib/utils";

export const BRAND_NAME = "Pathwise Prep";

/** Squared logo tile: a stepped path climbing to a goal marker. */
export function BrandMark({ className, size = 32 }: { className?: string; size?: number }) {
  return (
    <span
      className={cn("inline-flex shrink-0 items-center justify-center rounded-md bg-pathwise-teal text-white", className)}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg viewBox="0 0 24 24" width={size * 0.6} height={size * 0.6} fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="square">
        <path d="M4 19h5v-5h5V9h5" />
        <rect x="16.5" y="3.5" width="4" height="4" fill="currentColor" stroke="none" />
      </svg>
    </span>
  );
}

export function BrandLogo({ className, size = 32 }: { className?: string; size?: number }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <BrandMark size={size} />
      <span className="whitespace-nowrap text-sm font-bold tracking-tight">{BRAND_NAME}</span>
    </span>
  );
}
