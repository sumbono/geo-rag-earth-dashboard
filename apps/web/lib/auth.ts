/**
 * Session helper (Task 16): sign out and land on the public login page.
 *
 * `logout()` best-efforts `POST /api/auth/logout` (server revokes the
 * presented refresh row and clears both cookies) and then navigates to
 * `/login` regardless of the POST's outcome — a failed call (expired access
 * token, API down) must never trap the user on an authenticated view; the
 * cookies are httpOnly and die server-side on their own schedule.
 *
 * Spec §7 interplay: `apiFetch` silently refreshes a 401 first, so logging
 * out with an expired access token but valid refresh cookie still succeeds
 * (refresh → retry). The catch below is reached only when that refresh
 * failed too (`ApiError.needsLogin`) or the API is down — navigate either way.
 *
 * `navigate` defaults to a full-page location change (logout should reset
 * every bit of client state) and exists as a seam because jsdom cannot
 * navigate — production callers just use `logout()`.
 */
import { apiFetch } from "./api";

type Navigate = (href: string) => void;

const fullPageNavigate: Navigate = (href) => {
  window.location.assign(href);
};

/**
 * Validate a post-login return-to target (Plan 2 Task 10, user-approved
 * `?next=`): same-site absolute paths only. Must start with "/", but the
 * protocol-relative forms `//host` and `/\host` would leave the origin, so
 * they — and absolute URLs, and a missing param — fall back to `/dashboard`
 * (the pre-existing default; Door 1's flow is untouched without the param).
 */
export function safeNext(search: string): string {
  let raw: string | null = null;
  try {
    raw = new URLSearchParams(
      search.startsWith("?") ? search.slice(1) : search,
    ).get("next");
  } catch {
    raw = null;
  }
  if (
    raw &&
    raw.startsWith("/") &&
    !raw.startsWith("//") &&
    !raw.startsWith("/\\")
  ) {
    return raw;
  }
  return "/dashboard";
}

export async function logout(navigate: Navigate = fullPageNavigate): Promise<void> {
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
  } catch {
    // Best-effort: fall through to the redirect either way (see docstring).
  }
  navigate("/login");
}
