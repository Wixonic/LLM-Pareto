"""Static interactive HTML page for the Pareto charts."""

from __future__ import annotations

import html
import json
from pathlib import Path

from .config import BLACK, BLUE, GOLD, GREY, GRID


def _inline_svg(path: Path) -> str:
    text = Path(path).read_text(encoding="utf-8")
    start = text.find("<svg")
    if start < 0:
        raise ValueError(f"No <svg> element found in {path}")
    return text[start:].strip()


def _format_cost(value: float) -> str:
    if value <= 0:
        return "$0"
    if value < 0.001:
        return f"${value:.5f}"
    if value < 0.01:
        return f"${value:.4f}"
    if value < 1:
        return f"${value:.3f}"
    return f"${value:.2f}"


def _table_rows(points: list[dict]) -> str:
    ordered = sorted(points, key=lambda p: (p["cost"], -p["score"]))
    rows = []
    for point in ordered:
        name = html.escape(str(point["name"]))
        effort = html.escape(str(point.get("effort") or "—"))
        score = f"{point['score']:.1f}"
        if point.get("estimated_score"):
            score = f"≈ {score}"
        cost = _format_cost(float(point["cost"]))
        provider = html.escape(str(point.get("provider") or "—"))
        rows.append(
            f'<tr><td class="name">{name}</td><td>{effort}</td>'
            f'<td>{score}</td><td>{cost}</td><td>{provider}</td></tr>'
        )
    return "\n".join(rows)


def _css() -> str:
    return f"""
:root {{
  --black: {BLACK};
  --blue: {BLUE};
  --gold: {GOLD};
  --grey: {GREY};
  --grid: {GRID};
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: #fff;
  color: var(--black);
  font-family: Arial, "Liberation Sans", "DejaVu Sans", sans-serif;
  font-size: 14px;
  line-height: 1.45;
}}
header, main, footer {{
  max-width: 1800px;
  margin: 0 auto;
  padding-left: 24px;
  padding-right: 24px;
}}
header {{ padding-top: 28px; padding-bottom: 8px; }}
h1 {{ margin: 0 0 4px; font-size: 20px; font-weight: 600; }}
.lead {{ margin: 0; color: var(--grey); }}
.meta {{ margin: 6px 0 0; color: var(--grey); font-size: 12px; }}
main {{ padding-top: 8px; padding-bottom: 24px; }}
.chart {{ margin-top: 8px; }}
#router-chart svg {{ width: 100%; height: auto; display: block; }}
h2 {{ margin: 24px 0 8px; font-size: 14px; font-weight: 600; }}
.note {{ margin: 0 0 8px; color: var(--grey); font-size: 12px; }}
.table-wrap {{ overflow-x: auto; }}
table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}}
th, td {{
  padding: 6px 10px 6px 0;
  border-bottom: 1px solid var(--grid);
  text-align: left;
  white-space: nowrap;
}}
th {{ color: var(--grey); font-weight: 600; }}
td.name {{ min-width: 180px; white-space: normal; }}
.other ul {{ margin: 0; padding-left: 18px; color: var(--grey); }}
.other li {{ margin: 2px 0; }}
a {{ color: var(--blue); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
footer {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  padding-top: 12px;
  padding-bottom: 20px;
  border-top: 1px solid var(--grid);
  color: var(--grey);
  font-size: 11px;
}}
#tooltip {{
  position: fixed;
  z-index: 10;
  max-width: 340px;
  padding: 8px 10px;
  border: 1px solid #d4d4d4;
  border-radius: 4px;
  background: #fff;
  color: var(--black);
  font-size: 12px;
  line-height: 1.4;
  pointer-events: none;
}}
#tooltip strong {{ display: block; margin-bottom: 4px; }}
""".strip()


def _script(points: list[dict]) -> str:
    points_json = json.dumps(
        points, ensure_ascii=False, separators=(",", ":")
    ).replace("</", "<\\/")
    return f"""
(function () {{
  const points = {points_json};
  const svg = document.querySelector("#router-chart svg");
  const tip = document.getElementById("tooltip");
  if (!svg || !tip) return;
  const NS = "http://www.w3.org/2000/svg";

  function formatCost(value) {{
    if (value <= 0) return "$0";
    if (value < 0.001) return "$" + value.toFixed(5);
    if (value < 0.01) return "$" + value.toFixed(4);
    if (value < 1) return "$" + value.toFixed(3);
    return "$" + value.toFixed(2);
  }}

  function addLine(text) {{
    const line = document.createElement("div");
    line.textContent = text;
    tip.appendChild(line);
  }}

  function showTip(point, event) {{
    tip.replaceChildren();
    const title = document.createElement("strong");
    title.textContent = point.name;
    tip.appendChild(title);
    const label = point.estimated_score ? "Estimated score" : "Score";
    let scoreText = label + ": " + point.score.toFixed(1);
    if (Number.isFinite(point.lo) && Number.isFinite(point.hi)) {{
      scoreText += " (" + point.lo.toFixed(1) + "–" + point.hi.toFixed(1) + ")";
    }}
    addLine(scoreText);
    if (point.effort) addLine("Effort: " + point.effort);
    addLine("Cost: " + formatCost(point.cost) + " per task");
    if (point.provider) {{
      let providerText = "Provider: " + point.provider;
      if (point.quantization) providerText += " · " + point.quantization;
      addLine(providerText);
    }}
    if (Number.isFinite(point.official_price) &&
        Number.isFinite(point.router_price) &&
        Number.isFinite(point.price_ratio)) {{
      addLine("Price: $" + point.official_price.toFixed(2) + "/M list → $" +
              point.router_price.toFixed(2) + "/M router (×" +
              point.price_ratio.toFixed(2) + ")");
    }}
    if (point.status === "provisoire") {{
      let statusText = "Provisional";
      if (Number.isFinite(point.coverage)) {{
        statusText += " · coverage " + Math.round(point.coverage) + "%";
      }}
      addLine(statusText);
    }}
    tip.hidden = false;
    moveTip(event);
  }}

  function moveTip(event) {{
    const margin = 14;
    let left = event.clientX + margin;
    let top = event.clientY + margin;
    const rect = tip.getBoundingClientRect();
    if (left + rect.width > window.innerWidth - 8) {{
      left = event.clientX - rect.width - margin;
    }}
    if (top + rect.height > window.innerHeight - 8) {{
      top = event.clientY - rect.height - margin;
    }}
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = Math.max(8, top) + "px";
  }}

  const layer = document.createElementNS(NS, "g");
  points.forEach(function (point) {{
    const circle = document.createElementNS(NS, "circle");
    circle.setAttribute("cx", point.svg_x);
    circle.setAttribute("cy", point.svg_y);
    circle.setAttribute("r", 24);
    circle.setAttribute("fill", "transparent");
    circle.style.pointerEvents = "all";
    circle.style.cursor = "pointer";
    circle.addEventListener("mouseenter", function (event) {{
      showTip(point, event);
    }});
    circle.addEventListener("mousemove", moveTip);
    circle.addEventListener("mouseleave", function () {{
      tip.hidden = true;
    }});
    layer.appendChild(circle);
  }});
  svg.appendChild(layer);
}})();
""".strip()


def render_site(*, router_svg: Path, router_points: list[dict],
                score_date: str, prices_date: str, source_txt: str) -> str:
    svg = _inline_svg(router_svg)
    rows = _table_rows(router_points)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LLM Pareto</title>
<style>
{_css()}
</style>
</head>
<body>
<header>
  <h1>LLM Pareto</h1>
  <p class="lead">QuelleIA score vs OpenRouter estimated cost per task, for every reasoning effort. Hover a point for details.</p>
  <p class="meta">Score: {html.escape(score_date)} · Prices: {html.escape(prices_date)}</p>
</header>
<main>
  <section class="chart">
    <div id="router-chart">
{svg}
    </div>
  </section>
  <section>
    <h2>Frontier points</h2>
    <p class="note">≈ marks an estimated score.</p>
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>Model</th><th>Effort</th><th>Score</th><th>Cost / task</th><th>Provider</th></tr>
        </thead>
        <tbody>
{rows}
        </tbody>
      </table>
    </div>
  </section>
  <section class="other">
    <h2>Other charts</h2>
    <ul>
      <li><a href="pareto.svg">pareto.svg</a> — reference: QuelleIA score vs measured Artificial Analysis cost per task at max reasoning effort.</li>
      <li><a href="pareto.aa.svg">pareto.aa.svg</a> — QuelleIA score vs Artificial Analysis index at max reasoning effort.</li>
    </ul>
  </section>
</main>
<footer>
  <span>Score: {html.escape(score_date)} · Prices: {html.escape(prices_date)}</span>
  <span>{html.escape(source_txt)}</span>
</footer>
<div id="tooltip" hidden></div>
<script>
{_script(router_points)}
</script>
</body>
</html>
"""


def write_site(path: Path, **kwargs) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_site(**kwargs), encoding="utf-8")
