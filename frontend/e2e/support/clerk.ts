/** Clerk testing tokens need a development-instance secret. */
export function clerkTestingEnabled(): boolean {
  const key = process.env.CLERK_SECRET_KEY ?? "";
  return key.startsWith("sk_test_") && !key.includes("placeholder");
}
