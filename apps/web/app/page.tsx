import Link from "next/link";

/**
 * Public landing page — Workbench macrostructure (design.md): bordered nav →
 * slimmed hero (title + pitch) → two equal product doors (the landing's
 * primary content, design.md amendment 2026-12-20) → engineering band →
 * one dark graphite "How it works" band → single-line text-only footer.
 *
 * Door 1 (Geo-RAG) carries the sandbox creds and the walkthrough GIF
 * (moved here from the old preview band — testids and copy byte-stable);
 * Door 2 (Land Analysis) proves itself with the shipped first frame served
 * through the public /api proxy (works pre-login — Finding 1).
 */
export default function Home() {
  return (
    <div className="landing">
      {/* 1. bordered nav — GitHub link + ghost Log in; the doors own the solid accents */}
      <header className="landing__nav">
        <div className="landing__nav-inner">
          <span className="landing__brand">Geo-RAG Earth Dashboard</span>
          <nav className="landing__nav-links" aria-label="Header">
            <a
              className="landing__nav-link"
              href="https://github.com/sumbono/geo-rag-earth-dashboard"
              target="_blank"
              rel="noopener"
              aria-label="GitHub repository"
            >
              GitHub
            </a>
            <Link className="landing__nav-login" href="/login">
              Log in
            </Link>
          </nav>
        </div>
      </header>

      <main className="landing__main">
        {/* 2. slimmed hero — title + pitch; the action buttons and sandbox
            creds now live on Door 1 (design.md two-doors amendment). */}
        <section className="hero">
          <div className="hero__copy">
            <h1>Geo-RAG Earth Dashboard</h1>
            <p className="hero__pitch">
              Search Sentinel-2 satellite imagery of the Red Sea coast in plain
              English: describe what you want to see — turquoise coastal water,
              desert near the shoreline, cloud patterns — and a
              retrieval-augmented vision model finds the matching scenes, ranks
              them by relevance, and opens each hit on an interactive map with
              thumbnails, capture dates, and buoy telemetry alongside.
            </p>
          </div>
        </section>

        {/* 2b. two doors — equal product cards, one solid accent each */}
        <section className="doors" aria-label="Choose a product">
          <article className="door" data-testid="door-geo-rag">
            <div className="door__copy">
              <h2 className="door__title">Geo-RAG — search the Red Sea coast</h2>
              <p className="door__body">
                Plain-English retrieval over Sentinel-2 scenes: ranked results
                on an interactive map with thumbnails, capture dates, and buoy
                telemetry alongside.
              </p>
              <aside className="demo-card" data-testid="demo-access-card">
                <p className="demo-card__tagline">
                  Public sandbox — fixed sample of 100 Sentinel-2 chips (Red Sea,
                  single day) · full ingest pipeline included
                </p>
                <p className="demo-card__creds">
                  <span className="demo-card__field">
                    <span className="demo-card__label">Username</span>
                    <code className="demo-card__value">demo</code>
                  </span>
                  <span className="demo-card__field">
                    <span className="demo-card__label">Password</span>
                    <code className="demo-card__value">demo-pass-123</code>
                  </span>
                </p>
              </aside>
              <div className="door__actions">
                <Link className="button button--primary" href="/login">
                  Get started
                </Link>
              </div>
            </div>
            <figure className="preview__slot" data-testid="gif-slot">
              <img
                className="preview__img"
                src="/demo.gif"
                alt="Walkthrough: log in, search for water, open a result in the detail panel, draw an area on the map, and read buoy telemetry"
                width={800}
                height={500}
                loading="lazy"
              />
              <figcaption className="preview__label">
                Search-to-map walkthrough
              </figcaption>
            </figure>
          </article>

          <article className="door" data-testid="door-land-analysis">
            <div className="door__copy">
              <h2 className="door__title">
                Land Analysis — 25 years of surface heat across Saudi Arabia
              </h2>
              <p className="door__body">
                A precomputed 2002–2026 Landsat surface-temperature composite
                for the governorates: scrub the year on the map, rank regions,
                follow one region&rsquo;s series, and read the method&rsquo;s
                known limitations.
              </p>
              <div className="door__actions">
                <Link
                  className="button button--primary"
                  href="/login?next=/analysis"
                >
                  Open the explorer
                </Link>
              </div>
            </div>
            <figure className="preview__slot door__proof">
              <img
                className="preview__img"
                src="/api/analysis-assets/frames/frame_2026.webp"
                alt="Land-analysis frame for 2026: surface temperature across Saudi Arabia"
                width={2048}
                height={1692}
                loading="lazy"
              />
              <figcaption className="preview__label">
                Surface heat · 2026 frame
              </figcaption>
            </figure>
          </article>
        </section>

        {/* 3. engineering band — the 60-second skim's skill story (P0/P1
            Task 4). Text/CSS chips only: CSP img-src forbids external badge
            images. */}
        <section className="stack" aria-label="How it's built">
          <div className="stack__inner">
            <p className="stack__pitch">
              Built end-to-end — FastAPI · PostGIS + pgvector · RemoteCLIP
              embeddings · Next.js · MapLibre GL · Docker · GitHub Actions
            </p>
            <div className="stack__chips" data-testid="stack-chips">
              <span className="stack__chip">PostGIS/pgvector</span>
              <span className="stack__chip">RemoteCLIP</span>
              <span className="stack__chip">FastAPI</span>
              <span className="stack__chip">Next.js</span>
              <span className="stack__chip">MapLibre</span>
              <span className="stack__chip">Docker</span>
              <span className="stack__chip">CI + ~250 tests</span>
            </div>
            <a
              className="stack__link"
              href="https://github.com/sumbono/geo-rag-earth-dashboard"
            >
              Source &amp; architecture →
            </a>
          </div>
        </section>

        {/* 4. the one dark graphite band — 3 steps + what-you-get line */}
        <section className="how" aria-labelledby="how-title">
          <div className="how__inner">
            <h2 className="how__title" id="how-title">
              How it works
            </h2>
            <ol className="how__steps">
              <li className="how__step">
                <span className="how__step-label">Step 01</span>
                <h3 className="how__step-title">Describe in plain words</h3>
                <p className="how__step-body">
                  Write what you want to see — turquoise coastal water, desert
                  near the shoreline, cloud patterns.
                </p>
              </li>
              <li className="how__step">
                <span className="how__step-label">Step 02</span>
                <h3 className="how__step-title">Results rank by score</h3>
                <p className="how__step-body">
                  Every match carries a similarity score and sorts best-first — the
                  ranking is relative to your query, not an absolute probability.
                </p>
              </li>
              <li className="how__step">
                <span className="how__step-label">Step 03</span>
                <h3 className="how__step-title">Open any result</h3>
                <p className="how__step-body">
                  Click a row for details, imagery, and its location on the map.
                </p>
              </li>
            </ol>
            <p className="how__note">
              Score is the semantic similarity between your words and the scene,
              relative to the other results for this query. Date is the satellite
              capture date.
            </p>
          </div>
        </section>
      </main>

      {/* 5. single-line text-only footer — no links (accessibility-name discipline) */}
      <footer className="landing__footer">
        <p className="landing__footer-line">
          Geo-RAG Earth Dashboard · Retrieval-augmented search for Earth
          observation imagery · Sentinel-2 open data
        </p>
      </footer>
    </div>
  );
}
