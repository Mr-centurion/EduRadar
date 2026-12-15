"""Build a self-contained, offline-safe HTML results viewer from EduRadar export JSON."""

import argparse
import json
import sys
from pathlib import Path

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EduRadar Results Viewer</title>
<style>
  :root {
    --bg: #f6f7fb;
    --surface: #ffffff;
    --surface-2: #f0f2f8;
    --text: #111827;
    --muted: #4b5563;
    --border: #d1d5db;
    --accent: #4f46e5;
    --warn-bg: #fef3c7;
    --warn-text: #92400e;
    --info-bg: #e0e7ff;
    --info-text: #1e40af;
    --badge-high: #dcfce7;
    --badge-high-text: #166534;
    --badge-med: #fef9c3;
    --badge-med-text: #854d0e;
    --badge-low: #f3f4f6;
    --badge-low-text: #374151;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #0b0f19;
      --surface: #111827;
      --surface-2: #1f2937;
      --text: #f3f4f6;
      --muted: #9ca3af;
      --border: #374151;
      --accent: #818cf8;
      --warn-bg: #451a03;
      --warn-text: #fcd34d;
      --info-bg: #1e1b4b;
      --info-text: #c7d2fe;
      --badge-high: #064e3b;
      --badge-high-text: #a7f3d0;
      --badge-med: #422006;
      --badge-med-text: #fde68a;
      --badge-low: #1f2937;
      --badge-low-text: #d1d5db;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.45;
  }
  .hero {
    position: relative;
    overflow: hidden;
    padding: 28px 20px 22px;
    background: linear-gradient(135deg, #1e1b4b 0%, #0f172a 100%);
    color: #f9fafb;
  }
  .aurora-canvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    display: block;
    pointer-events: none;
  }
  .hero-inner {
    position: relative;
    z-index: 1;
    max-width: 1200px;
    margin: 0 auto;
  }
  .hero h1 { margin: 0 0 6px; font-size: 1.5rem; }
  .banners { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0; }
  .banner {
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 0.82rem;
    font-weight: 600;
  }
  .banner-info { background: var(--info-bg); color: var(--info-text); }
  .banner-warn { background: var(--warn-bg); color: var(--warn-text); }
  .stats { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 10px; font-size: 0.9rem; }
  .stat-pill {
    background: rgba(255, 255, 255, 0.12);
    padding: 4px 10px;
    border-radius: 8px;
  }
  .container { max-width: 1200px; margin: 18px auto; padding: 0 16px 40px; }
  .filters {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 10px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px;
    margin-bottom: 16px;
  }
  .filter-group label {
    display: block;
    font-size: 0.78rem;
    color: var(--muted);
    margin-bottom: 4px;
  }
  .filter-group select, .filter-group input[type="number"] {
    width: 100%;
    padding: 6px 8px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--surface-2);
    color: var(--text);
  }
  .filter-check {
    display: flex;
    align-items: center;
    gap: 6px;
    padding-top: 18px;
    font-size: 0.88rem;
  }
  .table-wrap {
    overflow-x: auto;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
  }
  table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
  th, td {
    text-align: left;
    padding: 10px 12px;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
  }
  th {
    background: var(--surface-2);
    cursor: pointer;
    user-select: none;
    white-space: nowrap;
  }
  th:hover { color: var(--accent); }
  .badge {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
  }
  .conf-high { background: var(--badge-high); color: var(--badge-high-text); }
  .conf-medium { background: var(--badge-med); color: var(--badge-med-text); }
  .conf-low { background: var(--badge-low); color: var(--badge-low-text); }
  .muted { color: var(--muted); font-size: 0.82rem; }
  .section-title { margin: 24px 0 10px; font-size: 1.1rem; }
  a { color: var(--accent); }
  @media (max-width: 720px) {
    .hero h1 { font-size: 1.2rem; }
    th, td { padding: 8px; font-size: 0.82rem; }
  }
</style>
</head>
<body>
  <header class="hero">
    <canvas id="aurora-canvas" class="aurora-canvas" aria-hidden="true"></canvas>
    <div class="hero-inner">
      <h1>EduRadar Results Viewer</h1>
      <div id="phrase-line" class="muted" style="color:#e5e7eb"></div>
      <div class="banners">
        <span class="banner banner-info">Ranked from cached data. No live calls were made.</span>
        <span class="banner banner-warn">Personal data: do not share this file</span>
      </div>
      <div id="stats-bar" class="stats"></div>
      <div id="coverage-bar" class="stats"></div>
    </div>
  </header>

  <main class="container">
    <section class="filters" aria-label="Filters">
      <div class="filter-group">
        <label for="f-category">Category</label>
        <select id="f-category"><option value="">All</option></select>
      </div>
      <div class="filter-group">
        <label for="f-confidence">Confidence</label>
        <select id="f-confidence">
          <option value="">All</option>
          <option value="high">high</option>
          <option value="medium">medium</option>
          <option value="low">low</option>
        </select>
      </div>
      <div class="filter-group">
        <label for="f-post">Source post</label>
        <select id="f-post"><option value="">All</option></select>
      </div>
      <div class="filter-group">
        <label for="f-min-score">Min score</label>
        <input id="f-min-score" type="number" min="0" max="10" placeholder="0">
      </div>
      <div class="filter-check">
        <input id="f-show-unscored" type="checkbox" checked>
        <label for="f-show-unscored">Show unscored</label>
      </div>
    </section>

    <div class="table-wrap">
      <table id="ranked-table">
        <thead>
          <tr>
            <th data-col="rank">Rank</th>
            <th data-col="score">Score</th>
            <th data-col="confidence">Confidence</th>
            <th data-col="category">Category</th>
            <th data-col="reason">Explanation</th>
            <th data-col="post_url">Source post(s)</th>
            <th data-col="comment_text">Evidence quote</th>
          </tr>
        </thead>
        <tbody id="ranked-body"></tbody>
      </table>
    </div>

    <h2 class="section-title">Excluded from ranking</h2>
    <div class="table-wrap">
      <table id="excluded-table">
        <thead>
          <tr>
            <th>Commenter</th>
            <th>Profile</th>
            <th>Source post</th>
            <th>Reason</th>
          </tr>
        </thead>
        <tbody id="excluded-body"></tbody>
      </table>
    </div>
  </main>

  <script type="application/json" id="eduradar-data">__EMBEDDED_JSON__</script>
  <script>
    (function () {
      const CONF_RANK = { high: 3, medium: 2, low: 1 };
      const data = JSON.parse(document.getElementById("eduradar-data").textContent);
      const posts = Array.isArray(data.posts) ? data.posts : [];
      const allRows = Array.isArray(data.rows) ? data.rows : [];
      const excludedRows = allRows.filter(r => Boolean(r.is_post_author));
      const mainRows = allRows.filter(r => !r.is_post_author);

      // Header phrase and counts
      document.getElementById("phrase-line").textContent =
        "Search phrase: " + (data.phrase || "K12 B2B Sales");

      const scoredCount = mainRows.filter(r => r.score !== null && r.score !== undefined).length;
      const unscoredCount = mainRows.length - scoredCount;
      const statsBar = document.getElementById("stats-bar");
      [
        "Total commenters: " + allRows.length,
        "Scored: " + scoredCount,
        "Unscored: " + unscoredCount,
        "Excluded (post authors): " + excludedRows.length,
      ].forEach(txt => {
        const span = document.createElement("span");
        span.className = "stat-pill";
        span.textContent = txt;
        statsBar.appendChild(span);
      });

      const covBar = document.getElementById("coverage-bar");
      posts.forEach((p, idx) => {
        const span = document.createElement("span");
        span.className = "stat-pill";
        span.textContent =
          "Post " + (idx + 1) + ": " + (p.captured_count ?? 0) + "/" +
          (p.displayed_comment_count ?? 0) + " (" + (p.coverage_pct ?? 0) + "%)";
        covBar.appendChild(span);
      });

      // Populate filters safely
      const catSel = document.getElementById("f-category");
      Array.from(new Set(mainRows.map(r => r.category).filter(Boolean))).sort().forEach(c => {
        const opt = document.createElement("option");
        opt.value = c;
        opt.textContent = c;
        catSel.appendChild(opt);
      });
      const postSel = document.getElementById("f-post");
      Array.from(new Set(mainRows.map(r => r.post_url).filter(Boolean))).forEach(u => {
        const opt = document.createElement("option");
        opt.value = u;
        opt.textContent = u;
        postSel.appendChild(opt);
      });

      let sortCol = "score";
      let sortAsc = false;

      function compareRows(a, b) {
        if (sortCol === "score" || sortCol === "rank") {
          const sa = (a.score === null || a.score === undefined) ? -1 : Number(a.score);
          const sb = (b.score === null || b.score === undefined) ? -1 : Number(b.score);
          if (sa !== sb) return sortAsc ? sa - sb : sb - sa;
          const ca = CONF_RANK[a.confidence] || 0;
          const cb = CONF_RANK[b.confidence] || 0;
          if (ca !== cb) return cb - ca;
          return String(a.commenter_name || "").localeCompare(String(b.commenter_name || ""));
        }
        if (sortCol === "confidence") {
          const ca = CONF_RANK[a.confidence] || 0;
          const cb = CONF_RANK[b.confidence] || 0;
          return sortAsc ? ca - cb : cb - ca;
        }
        const va = String(a[sortCol] || "");
        const vb = String(b[sortCol] || "");
        return sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
      }

      function appendProfileCell(tr, name, url) {
        const td = document.createElement("td");
        const nameDiv = document.createElement("div");
        nameDiv.textContent = name || "";
        td.appendChild(nameDiv);
        if (url) {
          let isHttps = false;
          try { isHttps = new URL(String(url)).protocol === "https:"; } catch (_) {}
          if (isHttps) {
            const a = document.createElement("a");
            a.href = url;
            a.rel = "noopener noreferrer";
            a.target = "_blank";
            a.className = "muted";
            a.textContent = url;
            td.appendChild(a);
          } else {
            const span = document.createElement("span");
            span.className = "muted";
            span.textContent = url;
            td.appendChild(span);
          }
        }
        tr.appendChild(td);
      }

      function render() {
        const fCat = catSel.value;
        const fConf = document.getElementById("f-confidence").value;
        const fPost = postSel.value;
        const minRaw = document.getElementById("f-min-score").value.trim();
        const minScore = minRaw === "" ? null : Number(minRaw);
        const showUnscored = document.getElementById("f-show-unscored").checked;

        const filtered = mainRows.filter(r => {
          const isUnscored = r.score === null || r.score === undefined;
          if (isUnscored && !showUnscored) return false;
          if (!isUnscored && minScore !== null && Number(r.score) < minScore) return false;
          if (isUnscored && minScore !== null && minScore > 0) return false;
          if (fCat && r.category !== fCat) return false;
          if (fConf && r.confidence !== fConf) return false;
          if (fPost && r.post_url !== fPost) return false;
          return true;
        }).sort(compareRows);

        const tbody = document.getElementById("ranked-body");
        tbody.textContent = "";
        filtered.forEach((r, idx) => {
          const tr = document.createElement("tr");
          const tdRank = document.createElement("td");
          tdRank.textContent = String(idx + 1);
          tr.appendChild(tdRank);

          const tdScore = document.createElement("td");
          tdScore.textContent = (r.score === null || r.score === undefined)
            ? "insufficient evidence"
            : String(r.score);
          tr.appendChild(tdScore);

          const tdConf = document.createElement("td");
          const badge = document.createElement("span");
          const cVal = r.confidence || "low";
          badge.className = "badge conf-" + (CONF_RANK[cVal] ? cVal : "low");
          badge.textContent = cVal;
          tdConf.appendChild(badge);
          tr.appendChild(tdConf);

          const tdCat = document.createElement("td");
          tdCat.textContent = r.category || "unknown";
          tr.appendChild(tdCat);

          const tdReason = document.createElement("td");
          tdReason.textContent = r.reason || "";
          tr.appendChild(tdReason);

          appendProfileCell(tr, r.post_author || "", r.post_url || "");

          const tdEv = document.createElement("td");
          const evText = r.comment_text || r.indicators || "";
          tdEv.textContent = evText;
          tr.appendChild(tdEv);

          tbody.appendChild(tr);
        });
      }

      // Render excluded post authors
      const exBody = document.getElementById("excluded-body");
      excludedRows.forEach(r => {
        const tr = document.createElement("tr");
        const tdName = document.createElement("td");
        tdName.textContent = r.commenter_name || "";
        tr.appendChild(tdName);
        appendProfileCell(tr, "", r.commenter_profile_url || "");
        const tdPost = document.createElement("td");
        tdPost.textContent = r.post_url || "";
        tr.appendChild(tdPost);
        const tdReason = document.createElement("td");
        tdReason.textContent = r.reason || "Excluded: post author";
        tr.appendChild(tdReason);
        exBody.appendChild(tr);
      });

      document.querySelectorAll("#ranked-table th[data-col]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.getAttribute("data-col");
          if (sortCol === col) sortAsc = !sortAsc;
          else { sortCol = col; sortAsc = (col !== "score"); }
          render();
        });
      });

      ["f-category", "f-confidence", "f-post", "f-min-score", "f-show-unscored"].forEach(id => {
        document.getElementById(id).addEventListener("input", render);
        document.getElementById(id).addEventListener("change", render);
      });
      render();

      // Lightweight inline WebGL2 Aurora header (no external resources)
      const canvas = document.getElementById("aurora-canvas");
      const gl = canvas && canvas.getContext("webgl2", { alpha: true, antialias: false });
      if (gl) {
        const vs = gl.createShader(gl.VERTEX_SHADER);
        gl.shaderSource(vs, "#version 300 es\nin vec2 p;void main(){gl_Position=vec4(p,0.0,1.0);}");
        gl.compileShader(vs);
        const fs = gl.createShader(gl.FRAGMENT_SHADER);
        gl.shaderSource(fs, `#version 300 es
precision highp float;
uniform vec2 uRes;
uniform float uTime;
out vec4 outColor;
void main(){
  vec2 uv = gl_FragCoord.xy / uRes;
  float w = 0.5 + 0.5 * sin(uv.x * 5.0 + uTime * 0.7) * cos(uv.y * 3.0 - uTime * 0.4);
  vec3 c1 = vec3(0.32, 0.15, 1.0);
  vec3 c2 = vec3(0.25, 0.85, 0.55);
  vec3 col = mix(c1, c2, w) * (0.28 + 0.25 * (1.0 - uv.y));
  outColor = vec4(col, 0.55);
}`);
        gl.compileShader(fs);
        const prog = gl.createProgram();
        gl.attachShader(prog, vs);
        gl.attachShader(prog, fs);
        gl.linkProgram(prog);
        const buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1,3,-1,-1,3]), gl.STATIC_DRAW);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
        const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        let rafId = 0;
        const draw = (t) => {
          canvas.width = canvas.clientWidth || 1;
          canvas.height = canvas.clientHeight || 1;
          gl.viewport(0, 0, canvas.width, canvas.height);
          gl.useProgram(prog);
          gl.uniform2f(gl.getUniformLocation(prog, "uRes"), canvas.width, canvas.height);
          gl.uniform1f(gl.getUniformLocation(prog, "uTime"), t * 0.001);
          gl.drawArrays(gl.TRIANGLES, 0, 3);
        };
        const tick = (t) => {
          rafId = 0;
          if (document.hidden || reduceMotion) return;
          draw(t);
          rafId = requestAnimationFrame(tick);
        };
        document.addEventListener("visibilitychange", () => {
          if (document.hidden && rafId) { cancelAnimationFrame(rafId); rafId = 0; }
          else if (!document.hidden && !reduceMotion && !rafId) { rafId = requestAnimationFrame(tick); }
        });
        draw(0);
        if (!reduceMotion && !document.hidden) rafId = requestAnimationFrame(tick);
      }
    })();
  </script>
</body>
</html>
"""


def build_viewer(input_path: str, out_path: str) -> Path:
    """Validate export JSON and write a self-contained HTML results viewer."""
    in_file = Path(input_path)
    if not in_file.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    try:
        data = json.loads(in_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in {input_path}: {exc}") from None

    if not isinstance(data, dict) or not isinstance(data.get("rows"), list) or not isinstance(data.get("posts"), list):
        raise ValueError("Invalid export JSON: expected object with 'posts' and 'rows' lists.")

    # Escape <, >, & so untrusted strings cannot break out of <script type="application/json">.
    safe_json = (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    html = HTML_TEMPLATE.replace("__EMBEDDED_JSON__", safe_json)

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(html, encoding="utf-8")

    rows = data["rows"]
    excluded = sum(1 for r in rows if r.get("is_post_author"))
    print(json.dumps({"rows": len(rows) - excluded, "excluded": excluded, "posts": len(data["posts"])}))
    return out_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Build offline HTML viewer for EduRadar results.")
    parser.add_argument("--input", required=True, help="Path to export JSON (e.g. out/eduradar_results.json)")
    parser.add_argument("--out", required=True, help="Path to output HTML file (e.g. out/eduradar_viewer.html)")
    args = parser.parse_args()
    try:
        build_viewer(args.input, args.out)
    except (FileNotFoundError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
