/**
 * Land-analysis client (Plan 2 Task 7): typed fetchers for the five public
 * `/api/analysis/*` endpoints — all through `apiFetch` for base-URL and
 * error-handling parity with the rest of the dashboard. URLs carry the
 * `/api` prefix because only `/api/*` is proxied by the Next middleware
 * (Finding 1).
 */

import type { Geometry } from "geojson";

import { apiFetch } from "./api";

/** Shipped manifest fields the UI reads; the manifest is open-ended. */
export interface AnalysisMeta {
  years: number[];
  /** [west, south, east, north] — the frame overlay's georeference. */
  frame_bounds: [number, number, number, number];
  known_limitations: string[];
  not_used: string;
  generated_at: string;
  selection_method: string;
  attribution: string;
  sensors?: string[];
  lst_method?: string;
  [key: string]: unknown;
}

export interface AnalysisRegionProperties {
  region_id: string;
  region_name: string;
  mean_c?: number | null;
  warming_rate_c_per_yr?: number | null;
  stats_year?: number;
  null_years?: number;
  [key: string]: unknown;
}

export interface RegionsFC {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    geometry: Geometry;
    properties: AnalysisRegionProperties;
  }>;
}

export interface SeriesPoint {
  year: number;
  mean_c: number | null;
  anomaly_c: number | null;
  warming_rate_c_per_yr: number | null;
}

export interface SeriesResponse {
  region_id: string;
  region_name: string;
  points: SeriesPoint[];
}

export type RankingMetric =
  | "mean_c"
  | "anomaly_c"
  | "warming_rate_c_per_yr"
  | "built_mean_c"
  | "green_mean_c";

export interface RankingRow {
  region_id: string;
  region_name: string;
  value: number | null;
}

export interface RankingResponse {
  year: number;
  metric: RankingMetric;
  rows: RankingRow[];
}

export interface FramesResponse {
  frames: Array<{ year: number; url: string }>;
  animation_url: string;
}

export const fetchMeta = (): Promise<AnalysisMeta> =>
  apiFetch<AnalysisMeta>("/api/analysis/meta");

export const fetchRegions = (): Promise<RegionsFC> =>
  apiFetch<RegionsFC>("/api/analysis/regions");

export const fetchSeries = (regionId: string): Promise<SeriesResponse> =>
  apiFetch<SeriesResponse>(
    `/api/analysis/series?region_id=${encodeURIComponent(regionId)}`,
  );

export const fetchRanking = (
  year: number,
  metric: RankingMetric,
): Promise<RankingResponse> =>
  apiFetch<RankingResponse>(
    `/api/analysis/ranking?year=${year}&metric=${encodeURIComponent(metric)}`,
  );

export const fetchFrames = (): Promise<FramesResponse> =>
  apiFetch<FramesResponse>("/api/analysis/frames");

/**
 * MapLibre ImageSource ring for `frame_bounds = [w, s, e, n]`: four DISTINCT
 * corners starting TOP-LEFT, CLOCKWISE — maplibre-gl 6.13 ImageSource docs:
 * "The coordinates start at the top left corner of the image and proceed in
 * clockwise order." (The plan's literal `[[w,s],[e,n],[e,n],[w,s]]` repeats
 * two points into a degenerate quad — ledgered ruling, Task 7.)
 */
export function frameRing(
  bounds: [number, number, number, number],
): [[number, number], [number, number], [number, number], [number, number]] {
  const [w, s, e, n] = bounds;
  return [
    [w, n], // top-left
    [e, n], // top-right
    [e, s], // bottom-right
    [w, s], // bottom-left
  ];
}
