import { expect, test } from "@playwright/test";

/**
 * Plan 2 Task 10 — the analysis explorer end-to-end proof, against the
 * compose stack (same demo creds as dashboard.spec.ts):
 *
 *   1. unauthenticated /analysis → redirected to /login (AuthGuard parity)
 *   2. landing Door 2 → login?next=/analysis → explorer renders rankings
 *      and the MethodPanel carries a known_limitations string from the
 *      LIVE meta (honesty panel, Review Focus #2)
 *   3. scrub the year → the shareable ?year= URL updates
 *   4. Door-1 regression: back through the landing, Geo-RAG search still
 *      returns results (the two-door rework must not break Door 1)
 *
 * Case 1 pins an EXPLICIT empty storageState (fresh-review Finding 2): it
 * must pass regardless of leftover JWT cookies from sibling specs/runs.
 * Every other case logs in explicitly — no shared storageState exists.
 */

/** The proven demo login — same helper shape as dashboard.spec.ts. */
async function login(page: import("@playwright/test").Page) {
  await page.goto("/login");
  await page.getByLabel("Username").fill("demo");
  await page.getByLabel("Password").fill("demo-pass-123");
  await page.getByRole("button", { name: "Log in", exact: true }).click();
}

test.describe("unauthenticated", () => {
  // Finding 2 — empty storageState so leftover cookies can never fake auth.
  test.use({ storageState: { cookies: [], origins: [] } });

  test("case 1: /analysis redirects to /login", async ({ page }) => {
    await page.goto("/analysis");
    await expect(page).toHaveURL(/\/login/);
  });
});

test.describe("signed in", () => {
  test("case 2: Door 2 → login?next → explorer renders rankings + live honesty", async ({
    page,
  }) => {
    await page.goto("/");
    await page
      .getByTestId("door-land-analysis")
      .getByRole("link")
      .click();
    await expect(page).toHaveURL(/next=%2Fanalysis|next=\/analysis/);
    await page.getByLabel("Username").fill("demo");
    await page.getByLabel("Password").fill("demo-pass-123");
    await page.getByRole("button", { name: "Log in", exact: true }).click();
    await expect(page).toHaveURL(/\/analysis/);

    // explorer renders: rankings panel + honesty method panel
    await expect(
      page.getByRole("region", { name: "Rankings" }),
    ).toBeVisible({ timeout: 30_000 });
    await expect(
      page.getByRole("region", { name: "Method and sources" }),
    ).toBeVisible();

    // the MethodPanel must show a known_limitations string from the LIVE
    // meta — not a hardcoded copy (Review Focus #2, end-to-end flavor)
    const metaResponse = await page.request.get("/api/analysis/meta");
    expect(metaResponse.ok()).toBe(true);
    const meta = await metaResponse.json();
    const limitation: string = meta.known_limitations[0];
    expect(limitation.length).toBeGreaterThan(10);
    await expect(page.getByText(limitation).first()).toBeVisible();
  });

  test("case 3: scrubbing the year updates the shareable ?year= URL", async ({
    page,
  }) => {
    await login(page);
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.goto("/analysis");
    const slider = page.getByRole("slider", { name: /year/i });
    await expect(slider).toHaveValue("2026", { timeout: 30_000 });
    await slider.fill("2010");
    await expect(page).toHaveURL(/year=2010/);
  });

  test("case 4: Door-1 regression — Geo-RAG search still returns results", async ({
    page,
  }) => {
    await page.goto("/");
    await page.getByTestId("door-geo-rag").getByRole("link").first().click();
    await expect(page).toHaveURL(/\/login(?!.*next=)/);
    await page.getByLabel("Username").fill("demo");
    await page.getByLabel("Password").fill("demo-pass-123");
    await page.getByRole("button", { name: "Log in", exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard$/);

    const searchInput = page.getByRole("searchbox", { name: "Search" });
    await expect(searchInput).toBeVisible();
    await searchInput.fill("turquoise coastal water");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    const results = page.getByRole("list", { name: "Search results" });
    // generous: cold encoder on the first search of a fresh stack
    await expect(results).toBeVisible({ timeout: 60_000 });
    await expect(results.getByRole("button").first()).toBeVisible();
  });
});
