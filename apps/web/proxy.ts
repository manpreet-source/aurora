import { NextResponse, type NextRequest } from "next/server";
import { ACCESS_COOKIE, decide } from "@/lib/auth/guard";

export function proxy(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  const d = decide({
    pathname,
    search,
    hasSessionCookie: req.cookies.has(ACCESS_COOKIE),
    reason: req.nextUrl.searchParams.get("reason"),
  });
  if (d.action === "redirect") return NextResponse.redirect(new URL(d.to, req.url));
  return NextResponse.next();
}

export const config = {
  // Skip API proxy, Next internals and static files.
  matcher: ["/((?!api/|_next/|favicon.ico|.*\\.[a-zA-Z0-9]+$).*)"],
};
