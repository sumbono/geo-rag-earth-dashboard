"use client";

import { useEffect, useRef } from "react";
import {
  Map as MapLibreMap,
  setWorkerUrl,
  type GeoJSONSource,
  type ImageSource,
  type StyleSpecification,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { frameRing, type RegionsFC } from "../../lib/analysis";

// Same same-origin worker pin as components/Map.tsx (R13): the worker is
// synced into public/ by scripts/sync-maplibre-worker.mjs (predev/prebuild).
setWorkerUrl("/maplibre-gl-worker.mjs");

/**
 * Sibling of components/Map.tsx for the land-analysis explorer (builder's
 * call, Task 7): Map's style and handle are draw/search-specific and its
 * map instance is not exposed, so the overlay cannot ride a wrapper — a
 * dedicated map keeps Door 1's proven Map untouched (zero regression risk).
 * It reuses Map's proven base (ESRI imagery, same tiles/attribution) and
 * adds: the `lst-frame` image source (frame raster georeferenced by
 * meta.frame_bounds via frameRing) under `lst-layer`, and governorate
 * outlines from the shipped regions GeoJSON with click → region select.
 *
 * Data arrives before mount (the explorer gates rendering on it), so the
 * style is built once; year changes go through ImageSource.updateImage.
 */

const ESRI_TILES =
  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const ESRI_SOURCE = "esri";
const FRAME_SOURCE = "lst-frame";
const FRAME_LAYER = "lst-layer";
const REGIONS_SOURCE = "analysis-regions";
const OUTLINES_LAYER = "analysis-outlines";

const style: StyleSpecification = {
  version: 8,
  sources: {
    [ESRI_SOURCE]: {
      type: "raster",
      tiles: [ESRI_TILES],
      tileSize: 256,
      maxzoom: 19,
      attribution: "Esri",
    },
  },
  layers: [{ id: "esri-imagery", type: "raster", source: ESRI_SOURCE }],
};

export interface AnalysisMapProps {
  /** Frame URL for the current year (from GET /analysis/frames). */
  frameUrl: string | null;
  /** [w, s, e, n] from meta.frame_bounds — single source of truth. */
  frameBounds: [number, number, number, number] | null;
  regions: RegionsFC | null;
  onRegionClick: (regionId: string) => void;
}

/** Container plus the observational e2e handle (same R13 pattern as Map.tsx). */
type MapContainer = HTMLDivElement & { __maplibreMap?: MapLibreMap };

export default function AnalysisMap({
  frameUrl,
  frameBounds,
  regions,
  onRegionClick,
}: AnalysisMapProps) {
  const containerRef = useRef<MapContainer | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const onRegionClickRef = useRef(onRegionClick);
  onRegionClickRef.current = onRegionClick;

  // Create the map once — SSR never runs this (typeof window belt-and-braces).
  useEffect(() => {
    if (typeof window === "undefined") return;
    const container = containerRef.current;
    if (!container) return;

    const map = new MapLibreMap({
      container,
      center: [45.1, 24.2], // frame_bounds centroid (KSA)
      zoom: 5,
      style,
    });
    mapRef.current = map;
    (container as MapContainer).__maplibreMap = map;

    map.on("load", () => {
      // Frame image source + raster layer (added once data exists — the
      // explorer only mounts this map after meta/regions/frames resolve).
      if (frameBounds) {
        map.addSource(FRAME_SOURCE, {
          type: "image",
          url: frameUrl ?? "",
          coordinates: frameRing(frameBounds),
        });
        map.addLayer({
          id: FRAME_LAYER,
          type: "raster",
          source: FRAME_SOURCE,
        });
      }
      map.addSource(REGIONS_SOURCE, {
        type: "geojson",
        data: regions ?? { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: OUTLINES_LAYER,
        type: "line",
        source: REGIONS_SOURCE,
        paint: {
          "line-color": "#38bdf8",
          "line-width": 1.5,
          "line-opacity": 0.9,
        },
      });
      map.on("click", OUTLINES_LAYER, (event) => {
        const feature = event.features?.[0];
        const id = feature?.properties?.region_id;
        if (typeof id === "string" && id) onRegionClickRef.current(id);
      });
      map.on("mouseenter", OUTLINES_LAYER, () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", OUTLINES_LAYER, () => {
        map.getCanvas().style.cursor = "";
      });
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
    // Mount-once: frame/region updates flow through the effects below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Year change → swap the image (url + coordinates) without rebuilding.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !frameUrl || !frameBounds) return;
    const apply = () => {
      const source = map.getSource(FRAME_SOURCE) as ImageSource | undefined;
      if (source && "updateImage" in source) {
        source.updateImage({ url: frameUrl, coordinates: frameRing(frameBounds) });
      }
    };
    if (map.getSource(FRAME_SOURCE)) apply();
    else map.once("load", apply);
  }, [frameUrl, frameBounds]);

  // Regions push (defensive: data normally arrives before mount).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !regions) return;
    const apply = () => {
      const source = map.getSource(REGIONS_SOURCE) as GeoJSONSource | undefined;
      source?.setData(regions);
    };
    if (map.getSource(REGIONS_SOURCE)) apply();
    else map.once("load", apply);
  }, [regions]);

  return (
    <div
      ref={containerRef}
      data-testid="analysis-map"
      style={{ position: "absolute", inset: 0 }}
    />
  );
}
