// Must reference the literal env name so Next.js inlines it at build time on the client.
export const BETA_MODE = process.env.NEXT_PUBLIC_BETA_MODE === "true";

export function isBetaMode(): boolean {
  return BETA_MODE;
}
