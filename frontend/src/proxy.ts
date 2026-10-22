import { clerkMiddleware } from "@clerk/nextjs/server";
import { isProtectedPath } from "@/lib/route-access";

// Only known signed-in sections require auth (see lib/route-access.ts). Anonymous pages
// match the backend's anonymous surface, and unknown paths fall through to the 404 page.
export default clerkMiddleware(async (auth, request) => {
  // Dev-mode bypass: skip Clerk auth for local development
  if (process.env.NODE_ENV === "development") {
    return;
  }

  if (isProtectedPath(request.nextUrl.pathname)) {
    await auth.protect();
  }
});

export const config = {
  matcher: [
    // Skip Next.js internals and static files
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
    "/__clerk/:path*",
  ],
};
