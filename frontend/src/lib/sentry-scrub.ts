/**
 * Sentry event scrubbing, matching backend/app/utils/sentry_scrub.py: no request bodies,
 * cookies, credentials, sensitive query params or email addresses; users by id only.
 */

export const FILTERED = "[Filtered]";

const SENSITIVE_HEADERS = new Set([
  "authorization",
  "proxy-authorization",
  "cookie",
  "set-cookie",
  "x-api-key",
  "x-clerk-auth-token",
  "x-forwarded-for",
  "x-real-ip",
]);
const SENSITIVE_PARAM = /token|key|secret|password|passwd|auth|code|sig|session|email/i;
const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;

type Dict = Record<string, unknown>;

function isDict(value: unknown): value is Dict {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function scrubQuery(query: string): string {
  const params = new URLSearchParams(query.startsWith("?") ? query.slice(1) : query);
  const out = new URLSearchParams();
  params.forEach((value, key) => out.append(key, SENSITIVE_PARAM.test(key) ? FILTERED : value));
  return out.toString();
}

export function scrubUrl(url: string): string {
  const q = url.indexOf("?");
  if (q === -1) return url;
  const hash = url.indexOf("#", q);
  const query = hash === -1 ? url.slice(q + 1) : url.slice(q + 1, hash);
  const rest = hash === -1 ? "" : url.slice(hash);
  return `${url.slice(0, q)}?${scrubQuery(query)}${rest}`;
}

function redactEmails(value: unknown): unknown {
  if (typeof value === "string") return value.replace(EMAIL, FILTERED);
  if (Array.isArray(value)) return value.map(redactEmails);
  if (isDict(value)) return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, redactEmails(v)]));
  return value;
}

function scrubRequest(request: Dict): void {
  delete request.data;
  delete request.cookies;
  delete request.env;
  if (isDict(request.headers)) {
    request.headers = Object.fromEntries(
      Object.entries(request.headers).filter(([k]) => !SENSITIVE_HEADERS.has(k.toLowerCase())),
    );
  }
  if (typeof request.query_string === "string" && request.query_string) {
    request.query_string = scrubQuery(request.query_string);
  } else if (request.query_string !== undefined && typeof request.query_string !== "string") {
    delete request.query_string;
  }
  if (typeof request.url === "string") request.url = scrubUrl(request.url);
}

/** beforeSend / beforeSendTransaction hook; never drops the event. */
export function scrubEvent<T>(event: T): T {
  const e = event as unknown as Dict;
  if (isDict(e.request)) scrubRequest(e.request);
  if (isDict(e.user)) e.user = e.user.id ? { id: e.user.id } : {};
  const crumbs = e.breadcrumbs;
  const values = isDict(crumbs) ? crumbs.values : crumbs;
  if (Array.isArray(values)) {
    for (const crumb of values) {
      if (isDict(crumb) && isDict(crumb.data) && typeof crumb.data.url === "string") {
        crumb.data.url = scrubUrl(crumb.data.url);
      }
    }
  }
  return redactEmails(e) as T;
}
