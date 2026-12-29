/* ============ sparkline.js：轻量 SVG 健康分 sparkline（无第三方依赖） ============ */
function escAttr(s){
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;" }[c]));
}

/** points: [{s|score, st|status, date}]；忽略 unknown；返回 SVG 字符串或空串。 */
export function sparkline(points, opts = {}){
  const width = Number(opts.width) || 120;
  const height = Number(opts.height) || 28;
  const pad = 3;
  const color = opts.color || "#5b8cff";
  const pts = (Array.isArray(points) ? points : []).map(p => ({
    s: Number(p.s ?? p.score),
    st: p.st ?? p.status ?? "",
    date: p.date || "",
  })).filter(p => Number.isFinite(p.s) && p.st !== "unknown");
  if(!pts.length) return "";
  const values = pts.map(p => p.s);
  const min = Math.min(...values), max = Math.max(...values);
  const span = max - min || 1;
  const xAt = i => pts.length === 1 ? (width - 2 * pad) / 2 : pad + i * (width - 2 * pad) / (pts.length - 1);
  const yAt = v => height - pad - ((v - min) / span) * (height - 2 * pad);
  const coords = pts.map((p, i) => [xAt(i), yAt(p.s)]);
  const poly = coords.map(c => c[0].toFixed(1) + "," + c[1].toFixed(1)).join(" ");
  const last = coords[coords.length - 1];
  const firstP = pts[0], lastP = pts[pts.length - 1];
  const label = (opts.label || "健康分趋势") + ": " + firstP.s + " → " + lastP.s + "（" + pts.length + " 天）";
  return '<svg class="spark" role="img" aria-label="' + escAttr(label) + '" viewBox="0 0 ' + width + " " + height +
    '" width="' + width + '" height="' + height + '" style="display:block;overflow:visible">' +
    (pts.length > 1 ? '<polyline fill="none" stroke="' + color + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points="' + poly + '"/>' : "") +
    '<circle cx="' + last[0].toFixed(1) + '" cy="' + last[1].toFixed(1) + '" r="2.2" fill="' + color + '"/>' +
    "</svg>";
}
