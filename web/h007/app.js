"use strict";

const CATEGORIES = [
  { key: "duplicate_segments", label: "重复线", types: ["duplicate_segments"] },
  { key: "contour_closure", label: "轮廓闭合 / 缺口",
    types: ["contour_gap", "open_contour_not_closed"] },
  { key: "endpoint_connectivity", label: "端点连接 / 断点",
    types: ["endpoint_gap", "endpoint_off_segment"] },
  { key: "circle_arc", label: "圆 / 圆弧", types: ["arc_distorted"] },
];

const BASIS_LABEL = {
  first_batch_ge_tau: "首批最高分 ≥ 0.90，提前停止",
  best_of_8: "补采后 8 个候选中最高分",
  best_first_batch_after_supplement_failure: "补采失败，取首批最高分",
  greedy_fallback: "无有效候选，贪心兜底",
  fixed_sample_n8_deploy_smoke: "固定样例（h004 N=8 部署 smoke）",
  fixed_sample_h006_ood_greedy: "固定样例（h006 OOD 贪心）",
  synthetic_demo_reference: "自建合成测试板（参考矢量，非模型输出）",
};

const REASON_LABEL = {
  first_batch_timeout: "首批请求超时",
  first_batch_request_error: "首批请求失败",
  base_fallback_timeout: "贪心兜底超时",
  base_fallback_request_error: "贪心兜底请求失败",
  base_fallback_failed: "贪心兜底也失败",
  preprocess_error: "预处理失败",
  inference_not_configured: "推理未接入（固定样例演示模式）",
  inference_backend_error: "推理后端错误",
  inference_backend_unavailable: "推理后端不可用",
  empty_input: "无输入图像",
  xml_parse_error: "SVG 无法解析",
  no_visible_geometry: "无可见几何",
  no_circular_geometry: "未检测到圆弧几何",
  no_open_endpoints: "没有开放端点",
};

const ISSUE_LABEL = {
  duplicate_segments: "重复线",
  contour_gap: "轮廓缺口",
  open_contour_not_closed: "回到起点但无闭合标记（提示）",
  endpoint_gap: "共线断点",
  endpoint_off_segment: "端点未接到线段（错接）",
  arc_distorted: "圆弧失真",
};

const state = {
  fileMeta: null,
  page: 1,
  conversion: null,
  zoom: 1,
  panX: 0,
  panY: 0,
  busy: false,
  issues: [],
};

const $ = (id) => document.getElementById(id);

function apiErrorText(data, status) {
  if (data && typeof data === "object") {
    if (data.message) return data.message;
    if (data.detail && data.detail.message) return data.detail.message;
    if (typeof data.detail === "string") return data.detail;
  }
  return `请求失败（HTTP ${status}）`;
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  if (!res.ok) throw new Error(apiErrorText(data, res.status));
  return data;
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function fmtBytes(n) {
  if (n == null) return "-";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

function fmtSec(v) {
  if (v === null || v === undefined) return "—";
  return `${Number(v).toFixed(3)} s`;
}

function orientLabel(o) {
  return { landscape: "横向", portrait: "纵向", square: "方形" }[o] || o || "-";
}

/* ---------------------------------------------------------- upload */

function showUploadError(msg) {
  const box = $("uploadError");
  if (!msg) { box.hidden = true; box.textContent = ""; return; }
  box.hidden = false;
  box.textContent = msg;
}

function renderFileInfo(meta) {
  const box = $("uploadInfo");
  box.hidden = false;
  box.innerHTML = "";
  const add = (k, v) => {
    box.appendChild(el("dt", "", k));
    box.appendChild(el("dd", "", v));
  };
  add("文件", meta.filename);
  add("类型", meta.kind === "pdf" ? "PDF" : meta.format.toUpperCase());
  add("大小", fmtBytes(meta.byte_size));
  if (meta.kind === "image") {
    add("尺寸", `${meta.width} × ${meta.height} px`);
    add("方向", orientLabel(meta.orientation));
  } else {
    add("页数", String(meta.pages.length));
  }
}

function setupPages(meta) {
  const controls = $("pageControls");
  const select = $("pageSelect");
  select.innerHTML = "";
  if (meta.kind !== "pdf") {
    controls.hidden = true;
    return;
  }
  controls.hidden = false;
  for (const p of meta.pages) {
    const opt = document.createElement("option");
    opt.value = String(p.page);
    const rot = p.rotation_deg ? ` · 旋转 ${p.rotation_deg}°` : "";
    opt.textContent = `第 ${p.page} 页 · ${p.width_pt}×${p.height_pt} pt · `
      + `${orientLabel(p.orientation)}${rot}`;
    select.appendChild(opt);
  }
  updatePageMeta();
}

function updatePageMeta() {
  const meta = state.fileMeta;
  if (!meta || meta.kind !== "pdf") { $("pageMeta").textContent = ""; return; }
  const p = meta.pages[state.page - 1];
  if (!p) return;
  $("pageMeta").textContent =
    `当前第 ${p.page} / ${meta.pages.length} 页 · ${p.width_pt}×${p.height_pt} pt`
    + ` · ${orientLabel(p.orientation)}`
    + (p.rotation_deg ? ` · 页面旋转 ${p.rotation_deg}°` : "");
}

async function loadPreview(page) {
  const meta = state.fileMeta;
  if (!meta) return;
  state.page = page;
  updatePageMeta();
  const img = $("originalLayer");
  img.src = `/api/preview/${meta.file_id}?page=${page}&t=${Date.now()}`;
  img.style.display = "";
  $("emptyHint").style.display = "none";
}

function clearConversionView() {
  state.conversion = null;
  state.issues = [];
  $("resultLayer").removeAttribute("src");
  $("resultLayer").style.display = "none";
  $("downloadLink").hidden = true;
  $("downloadLink").removeAttribute("href");
  $("overlayLayer").innerHTML = "";
  $("candidatesBox").innerHTML = "";
  $("versionBox").textContent = "";
  $("structureSummary").textContent = "尚未转换";
  $("structureSummary").className = "muted";
  $("structureGroups").innerHTML = "";
  $("statusDetail").textContent = "";
  $("retryBtn").hidden = true;
  $("dxfBtn").hidden = true;
  $("dxfBox").hidden = true;
  $("dxfBox").innerHTML = "";
  setStatus("idle", "等待转换");
}

function setStatus(kind, text) {
  const box = $("statusBox");
  box.className = `status ${kind}`;
  box.textContent = text;
}

async function handleFile(file) {
  if (!file) return;
  showUploadError("");
  clearConversionView();
  $("pageControls").hidden = true;
  $("uploadInfo").hidden = true;
  $("convertBtn").disabled = true;
  setStatus("processing", "处理中… 正在解析文件");
  const fd = new FormData();
  fd.append("file", file);
  try {
    const meta = await api("/api/upload", { method: "POST", body: fd });
    state.fileMeta = meta;
    state.page = 1;
    renderFileInfo(meta);
    setupPages(meta);
    await loadPreview(1);
    $("convertBtn").disabled = false;
    setStatus("idle", "已导入，点击“开始转换”");
  } catch (err) {
    state.fileMeta = null;
    setStatus("failed", "导入失败");
    showUploadError(err.message);
  }
}

/* --------------------------------------------------------- convert */

async function convertSample(smp) {
  if (state.busy) return;
  state.busy = true;
  $("convertBtn").disabled = true;
  showUploadError("");
  clearConversionView();
  setStatus("processing", `处理中… 正在载入示例「${smp.role}」并转换`);
  try {
    const data = await api(`/api/samples/${encodeURIComponent(smp.id)}/convert`,
                           { method: "POST" });
    const meta = data.file_meta;
    state.fileMeta = meta;
    state.page = 1;
    renderFileInfo(meta);
    setupPages(meta);
    await loadPreview(1);
    state.conversion = data;
    renderConversion(data);
  } catch (err) {
    state.conversion = null;
    setStatus("failed", "示例转换失败");
    $("statusDetail").textContent = err.message;
    renderStructure(null);
  } finally {
    state.busy = false;
    $("convertBtn").disabled = !state.fileMeta;
  }
}

async function convert() {
  const meta = state.fileMeta;
  if (!meta || state.busy) return;
  state.busy = true;
  $("convertBtn").disabled = true;
  clearConversionView();
  showUploadError("");
  setStatus("processing", "处理中… 推理与结构检查进行中");
  $("statusDetail").textContent = "";
  try {
    const data = await api("/api/convert", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_id: meta.file_id, page: state.page }),
    });
    state.conversion = data;
    renderConversion(data);
  } catch (err) {
    state.conversion = null;
    setStatus("failed", "失败");
    $("statusDetail").textContent = err.message;
    $("retryBtn").hidden = false;
    renderStructure(null);
  } finally {
    state.busy = false;
    $("convertBtn").disabled = false;
  }
}

function renderConversion(data) {
  const inf = data.inference;
  const sel = inf.selected || {};
  const selection = inf.selection || {};
  const detail = $("statusDetail");
  $("candidatesBox").innerHTML = "";
  $("versionBox").textContent = "";
  $("dxfBox").hidden = true;
  $("dxfBox").innerHTML = "";
  $("dxfBtn").hidden = true;

  if (inf.status === "ok") {
    const basis = BASIS_LABEL[selection.basis] || selection.basis || "—";
    let line = `成功 · ${basis}`;
    if (sel.sample !== null && sel.sample !== undefined) {
      line += ` · 选中 sample ${sel.sample}（selector ${
        sel.selector != null ? Number(sel.selector).toFixed(4) : "—"}）`;
    } else if (sel.source === "greedy_base") {
      line += ` · 选中贪心兜底（selector ${
        sel.selector != null ? Number(sel.selector).toFixed(4) : "—"}）`;
    } else if (sel.selector != null) {
      line += ` · selector ${Number(sel.selector).toFixed(4)}`;
    }
    if (inf.fallback_reason) {
      line += ` · 回退：${
        inf.fallback_reason === "no_valid_candidate" ? "无有效候选" : inf.fallback_reason}`;
    }
    setStatus("ok", line);
    const t = inf.timings || {};
    detail.textContent = [
      `输入 SHA-256: ${(inf.input_sha256 || "").slice(0, 16)}…`,
      `候选数 ${selection.candidates_generated ?? 0} · 生成次数 ${
        selection.generations ?? 0} · 停止于首批: ${
        selection.stopped_at_4 ? "是" : "否"}`,
      `耗时：预处理 ${fmtSec(t.preprocess_s)} · 生成 ${fmtSec(t.generate_s)}`
        + ` · 评分 ${fmtSec(t.scoring_s)} · 端到端 ${fmtSec(t.total_s)}`
        + (data.infer_wall_s != null ? `（服务端 ${fmtSec(data.infer_wall_s)}）` : ""),
      `版本：${(inf.version && inf.version.revision || "").slice(0, 12)}…`
        + ` · 协议 ${inf.version && inf.version.protocol || "—"}`,
    ].join("\n");
    if (inf.warnings && inf.warnings.length) {
      detail.textContent += "\n提示：" + inf.warnings.join("；");
    }

    const box = $("candidatesBox");
    if (Array.isArray(inf.candidates) && inf.candidates.length) {
      const row = el("div", "candidates");
      for (const c of inf.candidates) {
        const cls = c.sample === sel.sample && sel.source === "candidate"
          ? "chip best" : (!c.has_svg || c.selector == null ? "chip bad" : "chip");
        const txt = `s${c.sample} ${c.selector != null
          ? Number(c.selector).toFixed(4) : "无效"}`;
        const chip = el("span", cls, txt);
        chip.title = `${c.stage} · has_svg=${c.has_svg}`;
        row.appendChild(chip);
      }
      box.appendChild(row);
    }

    if (data.has_svg && data.preview_svg_url) {
      $("resultLayer").src = `${data.preview_svg_url}?t=${Date.now()}`;
      $("resultLayer").style.display = "";
      $("downloadLink").href = data.download_url;
      $("downloadLink").hidden = false;
      $("dxfBtn").hidden = false;
    }
    $("retryBtn").hidden = true;
    renderStructure(data.structure);
  } else {
    const reason = REASON_LABEL[inf.reason] || inf.reason || "未知失败";
    let line = `失败 · ${reason}`;
    if (inf.fallback_reason) {
      line += ` · 回退原因：${
        inf.fallback_reason === "no_valid_candidate"
          ? "无有效候选" : inf.fallback_reason}`;
    }
    setStatus("failed", line);
    detail.textContent = [
      inf.detail ? `详情：${inf.detail}` : "",
      `输入 SHA-256: ${(inf.input_sha256 || "").slice(0, 16)}…`,
      `候选数 ${selection.candidates_generated ?? 0} · 生成次数 ${
        selection.generations ?? 0}`,
    ].filter(Boolean).join("\n");
    $("resultLayer").removeAttribute("src");
    $("resultLayer").style.display = "none";
    $("downloadLink").hidden = true;
    $("retryBtn").hidden = false;
    renderStructure(null);
  }
}

/* ------------------------------------------------------ structure */

function measureText(measure) {
  if (!measure) return "";
  return Object.entries(measure)
    .filter(([k, v]) => k !== "positions" && (typeof v === "number"
      || typeof v === "boolean" || typeof v === "string"))
    .map(([k, v]) => `${k}=${typeof v === "number" ? Number(v).toFixed(3) : v}`)
    .join(" · ");
}

function markerPositions(issue) {
  if (issue.measure && Array.isArray(issue.measure.positions)
      && issue.measure.positions.length) {
    return issue.measure.positions;
  }
  return issue.position ? [issue.position] : [];
}

function renderStructure(structure) {
  const summary = $("structureSummary");
  const groups = $("structureGroups");
  groups.innerHTML = "";
  $("overlayLayer").innerHTML = "";
  state.issues = [];

  if (!structure) {
    summary.textContent = "未检测（没有可用的生成 SVG）";
    summary.className = "muted";
    for (const cat of CATEGORIES) {
      const div = el("div", "struct-section");
      div.appendChild(el("h3", "", "未检测"));
      div.appendChild(el("div", "muted small",
        `${cat.label}：未检测（无生成结果）`));
      groups.appendChild(div);
    }
    return;
  }
  if (!structure.evaluable) {
    const reason = REASON_LABEL[structure.not_evaluable_reason]
      || structure.not_evaluable_reason || "无法评估";
    summary.textContent = `无法评估：${reason}`;
    summary.className = "muted";
    for (const cat of CATEGORIES) {
      const div = el("div", "struct-section");
      div.appendChild(el("h3", "", "未检测 / 无法评估"));
      div.appendChild(el("div", "muted small", `${cat.label}：${reason}`));
      groups.appendChild(div);
    }
    return;
  }

  const issues = structure.issues || [];
  state.issues = issues;
  const sev = structure.summary.by_severity || {};
  summary.textContent = issues.length
    ? `已检测：发现 ${issues.length} 条可疑问题`
      + `（warning ${sev.warning || 0} / info ${sev.info || 0}）`
    : "已检测：未发现问题";
  summary.className = issues.length ? "warn-text" : "ok-text";

  const withIssues = [];
  const noIssues = [];
  const notDetected = [];
  for (const cat of CATEGORIES) {
    const catIssues = issues
      .map((issue, idx) => ({ issue, idx }))
      .filter(({ issue }) => cat.types.includes(issue.type));
    const metric = (structure.metrics || {})[cat.key] || {};
    if (catIssues.length) withIssues.push({ cat, catIssues });
    else if (metric.status === "ok") noIssues.push(cat);
    else notDetected.push({
      cat,
      reason: REASON_LABEL[metric.reason] || metric.reason
        || metric.status || "未检测",
    });
  }

  if (withIssues.length) {
    const sec = el("div", "struct-section");
    sec.appendChild(el("h3", "", "已检测，发现问题"));
    for (const { cat, catIssues } of withIssues) {
      sec.appendChild(el("h4", "cat-title", `${cat.label}（${catIssues.length}）`));
      for (const { issue, idx } of catIssues) {
        const card = el("div", `issue-card ${issue.severity || "warning"}`);
        card.dataset.idx = String(idx);
        const title = el("div", "issue-title");
        title.appendChild(el("span", "", ISSUE_LABEL[issue.type] || issue.type));
        title.appendChild(el("span", "sev", issue.severity || "warning"));
        card.appendChild(title);
        card.appendChild(el("div", "issue-msg", issue.message || ""));
        const pos = (issue.position || [0, 0]).map((v) => Number(v).toFixed(1));
        const elem = issue.element || {};
        const meta = `位置 (${pos[0]}, ${pos[1]}) · 元素 #${
          elem.index ?? "?"}${elem.id ? ` id=${elem.id}` : ""}${
          elem.tag ? ` <${elem.tag}>` : ""}`
          + (measureText(issue.measure)
            ? ` · ${measureText(issue.measure)}` : "");
        card.appendChild(el("div", "issue-meta", meta));
        card.addEventListener("click", () => selectIssue(idx));
        sec.appendChild(card);
      }
    }
    groups.appendChild(sec);
  }

  if (noIssues.length) {
    const sec = el("div", "struct-section");
    sec.appendChild(el("h3", "", "已检测，未发现问题"));
    const ul = el("ul");
    for (const cat of noIssues) ul.appendChild(el("li", "", cat.label));
    sec.appendChild(ul);
    groups.appendChild(sec);
  }

  if (notDetected.length) {
    const sec = el("div", "struct-section");
    sec.appendChild(el("h3", "", "未检测 / 无法评估"));
    const ul = el("ul");
    for (const item of notDetected) {
      ul.appendChild(el("li", "", `${item.cat.label}：${item.reason}`));
    }
    sec.appendChild(ul);
    groups.appendChild(sec);
  }

  drawMarkers(issues);
}

function drawMarkers(issues) {
  const svg = $("overlayLayer");
  svg.innerHTML = "";
  issues.forEach((issue, idx) => {
    for (const pos of markerPositions(issue)) {
      const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      c.setAttribute("cx", pos[0]);
      c.setAttribute("cy", pos[1]);
      c.setAttribute("r", "10");
      c.setAttribute("class",
        `marker ${issue.severity || "warning"}`);
      c.dataset.idx = String(idx);
      const title = document.createElementNS(
        "http://www.w3.org/2000/svg", "title");
      title.textContent = ISSUE_LABEL[issue.type] || issue.type;
      c.appendChild(title);
      c.addEventListener("click", (ev) => {
        ev.stopPropagation();
        selectIssue(idx, pos);
      });
      svg.appendChild(c);
    }
  });
}

function selectIssue(idx, markerPosition) {
  const issue = state.issues[idx];
  if (!issue) return;
  document.querySelectorAll(".issue-card").forEach((card) => {
    card.classList.toggle("selected", card.dataset.idx === String(idx));
  });
  document.querySelectorAll(".overlay-layer .marker").forEach((m) => {
    m.classList.toggle("selected", m.dataset.idx === String(idx));
  });
  // 同一问题可能有多个重叠区：点标记定位当前区域，点列表定位首个区域。
  const position = markerPosition ?? issue.position;
  if (position) zoomTo(position[0], position[1]);
}

/* --------------------------------------------------------- viewer */

function applyTransform() {
  $("canvas").style.transform =
    `translate(${state.panX}px, ${state.panY}px) scale(${state.zoom})`;
  $("zoomLabel").textContent = `${Math.round(state.zoom * 100)}%`;
}

function centerCanvas() {
  const stage = $("stage");
  state.zoom = 1;
  state.panX = Math.max(0, (stage.clientWidth - 512) / 2);
  state.panY = Math.max(0, (stage.clientHeight - 512) / 2);
  applyTransform();
}

function zoomAt(mx, my, factor) {
  const newZoom = Math.min(8, Math.max(0.5, state.zoom * factor));
  const ratio = newZoom / state.zoom;
  state.panX = mx - (mx - state.panX) * ratio;
  state.panY = my - (my - state.panY) * ratio;
  state.zoom = newZoom;
  applyTransform();
}

function zoomTo(x, y) {
  const stage = $("stage");
  const zoom = Math.max(state.zoom, 3);
  state.zoom = zoom;
  state.panX = stage.clientWidth / 2 - x * zoom;
  state.panY = stage.clientHeight / 2 - y * zoom;
  applyTransform();
}

/* --------------------------------------------------------- events */

$("fileInput").addEventListener("change", (e) => {
  const file = e.target.files && e.target.files[0];
  handleFile(file);
  e.target.value = "";
});

const dropzone = $("dropzone");
["dragenter", "dragover"].forEach((ev) => {
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
});
["dragleave", "drop"].forEach((ev) => {
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
  });
});
dropzone.addEventListener("drop", (e) => {
  const file = e.dataTransfer && e.dataTransfer.files
    && e.dataTransfer.files[0];
  if (file) handleFile(file);
});

$("pageSelect").addEventListener("change", async (e) => {
  const page = Number(e.target.value);
  if (!state.fileMeta) return;
  clearConversionView();
  try {
    await loadPreview(page);
    setStatus("idle", `已切换到第 ${page} 页，可开始转换`);
  } catch (err) {
    setStatus("failed", "预览失败");
    showUploadError(err.message);
  }
});

$("convertBtn").addEventListener("click", convert);
$("retryBtn").addEventListener("click", convert);

async function runDxfExport() {
  const conv = state.conversion;
  if (!conv || !conv.conversion_id) return;
  const box = $("dxfBox");
  box.hidden = false;
  box.innerHTML = "";
  box.appendChild(el("div", "dxf-title", "DXF 导出检查中…"));
  try {
    const data = await api(`/api/result/${conv.conversion_id}/dxf`,
                           { method: "POST" });
    box.innerHTML = "";
    box.appendChild(el("div", "dxf-title",
      data.status === "ok"
        ? "DXF 导出检查通过"
        : "DXF 导出未通过（已保留 SVG 下载）"));
    const units = data.units || {};
    const counts = Object.entries(data.entity_counts || {})
      .map(([k, v]) => `${k}×${v}`).join("、") || "无";
    const note = data.status === "ok"
      ? `实体：${counts}；单位：${
        units.calibrated ? "mm（$INSUNITS=4）"
          : "未校准（512px 归一化，非毫米）"}`
      : "原因：" + ((data.risks || []).filter((r) => r.blocking)
        .map((r) => r.message).join("；") || "未知");
    box.appendChild(el("div", "small", note));
    const risks = data.risks || [];
    if (risks.length) {
      const ul = el("ul", "risk-list");
      for (const r of risks) {
        ul.appendChild(el("li", r.blocking ? "risk-block" : "",
                          `${r.code}: ${r.message}`));
      }
      box.appendChild(ul);
    }
    if (data.status === "ok" && data.download_url) {
      const a = el("a", "btn small primary", "下载 DXF");
      a.href = data.download_url;
      a.setAttribute("download", "");
      box.appendChild(a);
    }
  } catch (err) {
    box.innerHTML = "";
    box.appendChild(el("div", "dxf-title", "DXF 导出检查失败"));
    box.appendChild(el("div", "small", err.message));
  }
}

$("dxfBtn").addEventListener("click", runDxfExport);

$("opacityRange").addEventListener("input", (e) => {
  const v = Number(e.target.value);
  $("opacityVal").textContent = `${v}%`;
  $("resultLayer").style.opacity = String(v / 100);
});
$("toggleOverlay").addEventListener("change", (e) => {
  $("overlayLayer").style.display = e.target.checked ? "" : "none";
});
$("toggleOriginal").addEventListener("change", (e) => {
  $("originalLayer").style.display = e.target.checked ? "" : "none";
});
$("toggleResult").addEventListener("change", (e) => {
  $("resultLayer").style.display = e.target.checked && state.conversion
    && state.conversion.has_svg ? "" : "none";
});

const stage = $("stage");
let drag = null;
stage.addEventListener("wheel", (e) => {
  if (!state.fileMeta) return;
  e.preventDefault();
  const rect = stage.getBoundingClientRect();
  const mx = e.clientX - rect.left;
  const my = e.clientY - rect.top;
  zoomAt(mx, my, e.deltaY < 0 ? 1.15 : 1 / 1.15);
}, { passive: false });

stage.addEventListener("pointerdown", (e) => {
  // 画布捕获指针后，浏览器会把标记的 click 转给画布。
  if (e.button !== 0 || e.target.closest(".marker")) return;
  drag = { x: e.clientX, y: e.clientY, panX: state.panX, panY: state.panY };
  stage.classList.add("dragging");
  if (stage.setPointerCapture) stage.setPointerCapture(e.pointerId);
});
stage.addEventListener("pointermove", (e) => {
  if (!drag) return;
  state.panX = drag.panX + (e.clientX - drag.x);
  state.panY = drag.panY + (e.clientY - drag.y);
  applyTransform();
});
function endDrag() {
  drag = null;
  stage.classList.remove("dragging");
}
stage.addEventListener("pointerup", endDrag);
stage.addEventListener("pointercancel", endDrag);

$("zoomIn").addEventListener("click", () => {
  zoomAt(stage.clientWidth / 2, stage.clientHeight / 2, 1.25);
});
$("zoomOut").addEventListener("click", () => {
  zoomAt(stage.clientWidth / 2, stage.clientHeight / 2, 1 / 1.25);
});
$("zoomReset").addEventListener("click", centerCanvas);
window.addEventListener("resize", () => {
  if (!state.fileMeta) return;
  applyTransform();
});

async function initSamples() {
  try {
    const d = await api("/api/samples");
    const box = $("sampleButtons");
    box.innerHTML = "";
    if (!d.samples || !d.samples.length) {
      $("sampleBox").hidden = true;
      return;
    }
    $("sampleBox").hidden = false;
    for (const s of d.samples) {
      const btn = el("button", "btn small sample-btn", s.role || s.id);
      btn.title = s.note || "";
      btn.addEventListener("click", () => convertSample(s));
      box.appendChild(btn);
    }
  } catch (err) {
    $("sampleBox").hidden = true;
  }
}

async function init() {
  centerCanvas();
  try {
    const h = await api("/api/health");
    $("modeBadge").textContent = h.infer_mode === "demo"
      ? `推理模式：固定样例（demo）· ${h.samples} 个样例`
      : `推理模式：${h.infer_mode}`;
  } catch (err) {
    $("modeBadge").textContent = "服务未就绪";
  }
  initSamples();
}
init();
