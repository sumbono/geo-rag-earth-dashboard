/**
 * Task 8: RankingsPanel (five-metric toggle, NULL → "no data", click →
 * select), SeriesChart (gap at null years — never zeros — plus honesty
 * annotation and a data table), RegionDetail (stats_year/null_years from
 * the shipped feature properties).
 *
 * Owns its lib/api mock so other suites' fetch counts stay isolated.
 */

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/api", () => ({
  apiFetch: vi.fn(),
}));

import { apiFetch } from "../lib/api";
import RankingsPanel from "../components/analysis/RankingsPanel";
import SeriesChart from "../components/analysis/SeriesChart";
import RegionDetail from "../components/analysis/RegionDetail";

const apiFetchMock = vi.mocked(apiFetch);

const RANKING = {
  year: 2026,
  metric: "mean_c",
  rows: [
    { region_id: "r1", region_name: "Hot Place", value: 48.2 },
    { region_id: "r2", region_name: "Mild Place", value: 41.0 },
    { region_id: "r3", region_name: "No Data Place", value: null },
  ],
};

const SERIES = {
  region_id: "3984122B90940708913135",
  region_name: "Ar Rayth",
  points: Array.from({ length: 25 }, (_, i) => {
    const year = 2002 + i;
    return {
      year,
      mean_c: year === 2012 ? null : 40 + (i % 5),
      anomaly_c: year === 2012 ? null : (i % 5) - 2,
      warming_rate_c_per_yr: 0.10877712714381398,
    };
  }),
};

beforeEach(() => {
  apiFetchMock.mockReset();
});

describe("RankingsPanel", () => {
  it("renders rows and shows NULL values as 'no data', never 0", async () => {
    apiFetchMock.mockResolvedValue(RANKING);
    render(
      <RankingsPanel year={2026} onSelect={vi.fn()} selectedRegionId={null} />,
    );
    expect(await screen.findByText("Hot Place")).toBeInTheDocument();
    expect(screen.getByText("no data")).toBeInTheDocument();
    expect(screen.queryByText("0")).toBeNull();
  });

  it("refetches with the allowlisted metric when the toggle changes", async () => {
    apiFetchMock.mockResolvedValue(RANKING);
    render(
      <RankingsPanel year={2026} onSelect={vi.fn()} selectedRegionId={null} />,
    );
    await screen.findByText("Hot Place");
    fireEvent.click(screen.getByRole("button", { name: "Built-up" }));
    await waitFor(() =>
      expect(apiFetchMock).toHaveBeenCalledWith(
        expect.stringContaining("metric=built_mean_c"),
      ),
    );
    expect(apiFetchMock).toHaveBeenCalledWith(
      expect.stringContaining("year=2026"),
    );
  });

  it("refetches when the (committed) year changes", async () => {
    apiFetchMock.mockResolvedValue(RANKING);
    const { rerender } = render(
      <RankingsPanel year={2026} onSelect={vi.fn()} selectedRegionId={null} />,
    );
    await screen.findByText("Hot Place");
    apiFetchMock.mockClear();
    rerender(
      <RankingsPanel year={2010} onSelect={vi.fn()} selectedRegionId={null} />,
    );
    await waitFor(() =>
      expect(apiFetchMock).toHaveBeenCalledWith(
        expect.stringContaining("year=2010"),
      ),
    );
  });

  it("clicking a row selects that region", async () => {
    apiFetchMock.mockResolvedValue(RANKING);
    const onSelect = vi.fn();
    render(
      <RankingsPanel year={2026} onSelect={onSelect} selectedRegionId={null} />,
    );
    fireEvent.click(await screen.findByRole("button", { name: /hot place/i }));
    expect(onSelect).toHaveBeenCalledWith("r1");
  });
});

describe("SeriesChart", () => {
  it("asks for a selection instead of fetching when no region is chosen", () => {
    render(<SeriesChart regionId={null} />);
    expect(screen.getByText(/select a region/i)).toBeInTheDocument();
    expect(apiFetchMock).not.toHaveBeenCalled();
  });

  it("gaps null years (never zeros), annotates them, and tables them", async () => {
    apiFetchMock.mockResolvedValue(SERIES);
    const { container } = render(<SeriesChart regionId="3984122B90940708913135" />);
    await waitFor(() => expect(apiFetchMock).toHaveBeenCalledTimes(1));

    // the null at 2012 splits the line into two segments (a gap, not a 0)
    const polylines = container.querySelectorAll("polyline");
    expect(polylines.length).toBeGreaterThanOrEqual(2);

    // honesty annotation names the missing year(s) — data-derived copy
    // (match the annotation's parenthesized year; the table cell "2012"
    // would otherwise make findByText throw on multiple matches)
    expect(await screen.findByText(/\(2012\)/)).toBeInTheDocument();
    expect(screen.getByText(/missing data/i)).toBeInTheDocument();

    // the table view shows "no data" for the null year, never 0
    const table = await screen.findByRole("table");
    const row2012 = within(table).getByText("2012").closest("tr");
    expect(row2012).toBeTruthy();
    expect(within(row2012 as HTMLElement).getByText("no data")).toBeInTheDocument();
  });
});

describe("RegionDetail", () => {
  it("prompts for a selection when nothing is chosen", () => {
    render(<RegionDetail region={null} />);
    expect(screen.getByText(/click a map outline/i)).toBeInTheDocument();
  });

  it("shows the shipped stats (stats_year, null_years, mean, warming rate)", () => {
    render(
      <RegionDetail
        region={{
          region_id: "3984122B90940708913135",
          region_name: "Ar Rayth",
          mean_c: 43.7,
          warming_rate_c_per_yr: 0.109,
          stats_year: 2026,
          null_years: 1,
        }}
      />,
    );
    expect(screen.getByRole("heading", { name: "Ar Rayth" })).toBeInTheDocument();
    expect(screen.getByText("2026")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByText(/43\.7/)).toBeInTheDocument();
    expect(screen.getByText(/0\.109/)).toBeInTheDocument();
  });
});

describe("SeriesChart honesty (deferred minors #3 and #4)", () => {
  it("derives the aria-label year range from the data, never hardcoded", async () => {
    const shortSeries = {
      region_id: "r-short",
      region_name: "Short Span",
      points: [2010, 2011, 2012].map((year) => ({
        year,
        mean_c: 40,
        anomaly_c: 0,
        warming_rate_c_per_yr: 0.1,
      })),
    };
    apiFetchMock.mockResolvedValue(shortSeries);
    render(<SeriesChart regionId="r-short" />);
    await waitFor(() => expect(apiFetchMock).toHaveBeenCalledTimes(1));
    const img = screen.getByRole("img");
    // hardcoded "2002 to 2026" would fail here — label must say 2010 to 2012
    expect(img.getAttribute("aria-label")).toContain("2010 to 2012");
    expect(img.getAttribute("aria-label")).not.toContain("2002");
  });

  it("renders an honest empty state when every year is null (no NaN chart)", async () => {
    const allNull = {
      region_id: "r-null",
      region_name: "All Null",
      points: [2002, 2003, 2004].map((year) => ({
        year,
        mean_c: null,
        anomaly_c: null,
        warming_rate_c_per_yr: null,
      })),
    };
    apiFetchMock.mockResolvedValue(allNull);
    const { container } = render(<SeriesChart regionId="r-null" />);
    await waitFor(() => expect(apiFetchMock).toHaveBeenCalledTimes(1));
    // no Infinity/NaN ever reaches the DOM
    expect(container.innerHTML).not.toContain("NaN");
    expect(container.innerHTML).not.toContain("Infinity");
    // and the user gets an honest message instead of a broken chart
    expect(await screen.findByText(/no data/i)).toBeInTheDocument();
    expect(container.querySelector("polyline")).toBeNull();
  });
});
