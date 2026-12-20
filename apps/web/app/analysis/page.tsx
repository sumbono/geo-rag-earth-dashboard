"use client";

import AuthGuard from "../../components/AuthGuard";
import AnalysisExplorer from "../../components/analysis/AnalysisExplorer";

/**
 * Land-analysis explorer route (Plan 2 Task 7): the page is guarded exactly
 * like /dashboard (AuthGuard semantics from dashboard/layout.tsx — the
 * layout wraps every /dashboard route; verified on origin/main cb57ad0),
 * while the analysis API endpoints stay public (spec D9 gated the page,
 * not the data — the frame image and video need cookie-free fetches).
 */
export default function AnalysisPage() {
  return (
    <AuthGuard>
      <AnalysisExplorer />
    </AuthGuard>
  );
}
