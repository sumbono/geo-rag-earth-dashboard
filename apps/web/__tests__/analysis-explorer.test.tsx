/**
 * Task 7: AnalysisExplorer fetches meta/regions/frames on mount, defaults
 * the year to the last manifest year, and degrades a missing-fixtures 404
 * to an honest inline notice (never a crash).
 *
 * Owns its mocks (maplibre + lib/api) so other suites' fetch counts stay
 * isolated — same discipline as coverage_fetch.test.tsx.
 */

import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("maplibre-gl", () => {
  class MockMap {
    on = vi.fn();
    once = vi.fn();
    getSource = vi.fn(() => undefined);
    getSourceOfType = vi.fn(() => undefined);
    addSource = vi.fn();
    addLayer = vi.fn();
    remove = vi.fn();
    flyTo = vi.fn();
    constructor(_options: unknown) {}
  }
  return {
    default: { Map: MockMap, Popup: class MockPopup {} },
    Map: MockMap,
    Popup: class MockPopup {},
    setWorkerUrl: vi.fn(),
  };
});

vi.mock("../lib/api", () => ({
  apiFetch: vi.fn(),
}));

import { apiFetch } from "../lib/api";
import AnalysisExplorer from "../components/analysis/AnalysisExplorer";

const YEARS = Array.from({ length: 25 }, (_, i) => 2002 + i);

const META = {
  years: YEARS,
  frame_bounds: [34.5, 16.3, 55.7, 32.2] as [number, number, number, number],
  known_limitations: ["one", "two", "three", "four"],
  not_used: "Google Earth Engine",
  generated_at: "2026-12-19T00:00:00Z",
  selection_method: "test",
  attribution: "Landsat: USGS",
};

const REGIONS = {
  type: "FeatureCollection",
  features: [
    {
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] },
      properties: { region_id: "r1", region_name: "Region One" },
    },
  ],
};

const FRAMES = {
  frames: YEARS.map((y) => ({
    year: y,
    url: `/api/analysis-assets/frames/frame_${y}.webp`,
  })),
  animation_url: "/api/analysis-assets/animation/land_analysis_ksa.mp4",
};

const apiFetchMock = vi.mocked(apiFetch);

beforeEach(() => {
  apiFetchMock.mockReset();
});

afterEach(() => {
  vi.clearAllMocks();
});

function stubFixtures() {
  apiFetchMock.mockImplementation((path: string) => {
    if (path.endsWith("/analysis/meta")) return Promise.resolve(META);
    if (path.endsWith("/analysis/regions")) return Promise.resolve(REGIONS);
    if (path.endsWith("/analysis/frames")) return Promise.resolve(FRAMES);
    if (path.includes("/analysis/ranking")) {
      return Promise.resolve({ year: 2026, metric: "mean_c", rows: [] });
    }
    if (path.includes("/analysis/series")) {
      return Promise.resolve({
        region_id: "r1",
        region_name: "Region One",
        points: [],
      });
    }
    return Promise.reject(new Error(`unexpected fetch: ${path}`));
  });
}

describe("AnalysisExplorer", () => {
  it("fetches meta, regions, and frames on mount; year defaults to the last manifest year", async () => {
    stubFixtures();
    render(<AnalysisExplorer />);
    await waitFor(() =>
      expect(apiFetchMock).toHaveBeenCalledWith("/api/analysis/meta"),
    );
    expect(apiFetchMock).toHaveBeenCalledWith("/api/analysis/regions");
    expect(apiFetchMock).toHaveBeenCalledWith("/api/analysis/frames");
    const slider = await screen.findByRole("slider", { name: /year/i });
    expect(slider).toHaveValue("2026");
  });

  it("shows an honest inline notice when fixtures are not installed (404)", async () => {
    apiFetchMock.mockRejectedValue(
      Object.assign(new Error("analysis fixtures not installed"), {
        status: 404,
      }),
    );
    render(<AnalysisExplorer />);
    expect(
      await screen.findByText(/fixtures not installed/i),
    ).toBeInTheDocument();
    expect(screen.queryByRole("slider", { name: /year/i })).toBeNull();
  });
});

describe("nav chrome (deferred minor #2)", () => {
  it("offers links back to the landing and the dashboard", async () => {
    stubFixtures();
    render(<AnalysisExplorer />);
    const home = await screen.findByRole("link", {
      name: /geo-rag earth dashboard/i,
    });
    expect(home).toHaveAttribute("href", "/");
    const dash = screen.getByRole("link", { name: "Dashboard" });
    expect(dash).toHaveAttribute("href", "/dashboard");
    // current location is labelled, not linked
    expect(screen.getByText("Land Analysis")).toBeInTheDocument();
  });
});
