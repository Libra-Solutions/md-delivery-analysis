// Sign-in gate for every page and /api call (Next 16 "proxy", formerly middleware). FastAPI decides who is signed
// in (lib/session-check.ts); FastAPI also rejects every /api call on its own.
import { NextResponse, type NextRequest } from "next/server";
import { decide, whoIs } from "@/lib/session-check";

/** Routes FastAPI answers for anyone: signing in and out, the sign-in state, and the data version. */
const OPEN_API = ["/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/auth/password", "/api/version"];

function json(status: number, detail: string, code: string): NextResponse {
  return NextResponse.json({ detail, code }, { status });
}

export async function proxy(req: NextRequest): Promise<NextResponse> {
  const { pathname, search } = req.nextUrl;
  if (OPEN_API.includes(pathname)) return NextResponse.next();
  const isApi = pathname.startsWith("/api/");
  let me;
  try {
    me = await whoIs(req.headers.get("cookie"));
  } catch {
    return isApi ? json(503, "The API is not answering.", "unavailable") : new NextResponse("The API is not answering.", { status: 503 });
  }
  const verdict = decide(me, pathname, req.method);
  const to = (path: string) => NextResponse.redirect(new URL(path, req.url));
  switch (verdict.kind) {
    case "allow":
      return NextResponse.next();
    case "redirect":
      return to(verdict.to);
    case "home":
      return to("/");
    case "sign_in":
      return isApi ? json(401, "Sign in to use this app.", "sign_in_required") : to("/login?next=" + encodeURIComponent(pathname + search));
    case "change_password":
      return isApi ? json(403, "Change your password first.", "password_change_required") : to("/account/password");
    case "not_authorised":
      return isApi
        ? json(
            403,
            pathname.startsWith("/api/admin/") ? "You are not authorised to manage users." : "You are not authorised to view this.",
            "not_authorised",
          ) : to("/denied");
  }
}

export const config = {
  // Everything except Next's own build assets.
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
