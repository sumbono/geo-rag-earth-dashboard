/**
 * Task 10: the two-door landing — Door 1 (Geo-RAG) and Door 2 (Land
 * Analysis) with their exact CTAs and Door 2's proof asset loaded through
 * the public /api proxy (Finding 1: only /api/* reaches the backend, so
 * the frame must be fetched pre-login via that prefix).
 *
 * A NEW file: __tests__/landing.test.tsx stays byte-untouched (the plan
 * pins it as pass-unmodified).
 */

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Page from "../app/page";

describe("two-door landing", () => {
  it("renders both doors with their exact CTAs", () => {
    render(<Page />);
    const door1 = within(screen.getByTestId("door-geo-rag"));
    const door2 = within(screen.getByTestId("door-land-analysis"));
    expect(
      door1.getByRole("heading", { name: /geo-rag/i }),
    ).toBeInTheDocument();
    expect(
      door2.getByRole("heading", { name: /land analysis/i }),
    ).toBeInTheDocument();
    // Door 1 → plain login; Door 2 → login with return-to /analysis
    expect(
      door1.getByRole("link").getAttribute("href"),
    ).toBe("/login");
    expect(
      door2.getByRole("link").getAttribute("href"),
    ).toBe("/login?next=/analysis");
  });

  it("loads Door 2's proof frame through the /api proxy prefix", () => {
    render(<Page />);
    const img = screen.getByTestId("door-land-analysis").querySelector("img");
    expect(img).not.toBeNull();
    expect(img?.getAttribute("src")).toBe(
      "/api/analysis-assets/frames/frame_2026.webp",
    );
    expect(img?.getAttribute("alt")).toBeTruthy();
  });

  it("keeps the walkthrough GIF inside Door 1's card", () => {
    render(<Page />);
    const door1 = within(screen.getByTestId("door-geo-rag"));
    expect(door1.getByTestId("gif-slot")).toBeInTheDocument();
  });
});
