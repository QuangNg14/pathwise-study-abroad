import "server-only";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/** Server-side read of a public catalog endpoint; null when the API is unreachable. */
export async function fetchPublicCatalog<T>(path: string): Promise<T | null> {
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      next: { revalidate: 3600 },
      signal: AbortSignal.timeout(8000),
    });
    return res.ok ? ((await res.json()) as T) : null;
  } catch {
    return null;
  }
}
