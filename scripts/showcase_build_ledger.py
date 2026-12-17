#!/usr/bin/env python3
"""Build the report ledger (papers/usvg-tech-report/ledger.json) from evidence.

Every number cited in papers/usvg-tech-report/report.md must appear here with
its source file and SHA-256. Values are read from the evidence files (or
manually transcribed for the markdown h001 record) at build time.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "papers/usvg-tech-report/ledger.json"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def main():
    entries = []

    def add(eid, label, value, unit, source):
        path = ROOT / source
        if not path.is_file():
            raise SystemExit(f"missing ledger source: {source}")
        entries.append({
            "id": eid, "label": label, "value": value, "unit": unit,
            "source": source, "source_sha256": sha(path)})

    # h001 — registered smoke (record.md; h001 has no JSON summary in repo)
    h001 = "research/h001-pilot-smoke/studies/s001-registered-smoke/record.md"
    add("h001.loss_first", "s001 首步 loss", 3.7585, "nats", h001)
    add("h001.loss_last", "s001 末步 loss", 2.0992, "nats", h001)
    add("h001.steps", "s001 训练步数", 10, "steps", h001)
    add("h001.gpu_seconds", "s001 L4 训练秒数", 466, "s", h001)
    add("h001.cost_usd", "s001 预估成本", 0.162, "USD", h001)
    add("h001.sec_per_sample", "实测训练速度", 4.95, "s/sample", h001)

    # h002 — baseline & LoRA
    b = load("runs/h002-baseline-full50/eval_report.json")
    l = load("runs/h002-finetune/eval_report.json")
    bs, ls = "runs/h002-baseline-full50/eval_report.json", \
        "runs/h002-finetune/eval_report.json"
    add("h002.base.renderable_rate", "h002 base 可渲染率",
        b["renderable_rate"], "ratio", bs)
    add("h002.base.f1_all", "h002 base 全 50 记 0 F1",
        b["line_f1_mean_all"], "F1", bs)
    add("h002.base.f1_renderable", "h002 base 可渲染子集 F1",
        b["line_f1_mean_renderable"], "F1", bs)
    add("h002.lora.renderable_rate", "h002 LoRA 可渲染率",
        l["renderable_rate"], "ratio", ls)
    add("h002.lora.f1_all", "h002 LoRA 全 50 记 0 F1",
        l["line_f1_mean_all"], "F1", ls)
    add("h002.lora.f1_renderable", "h002 LoRA 可渲染子集 F1",
        l["line_f1_mean_renderable"], "F1", ls)

    # h004 — adaptive best-of-N / early stop
    v = load("runs/h004-bestofn/h004-gate/final/verdict.json")
    q = load("runs/h004-bestofn/h004-gate/final/quality_confirm_early_summary.json")
    c = load("runs/h004-bestofn/h004-gate/final/cost_pilot_early_summary.json")
    vs = "runs/h004-bestofn/h004-gate/final/verdict.json"
    add("h004.verdict", "h004 机械终判", v["verdict"], "text", vs)
    add("h004.tau", "h004 早停阈值", v["tau"], "selector", vs)
    add("h004.quality_mean_f1", "h004 confirm36 F1",
        v["recomputed"]["quality_mean_f1"], "F1", vs)
    add("h004.quality_severe", "h004 confirm36 严重退化",
        v["recomputed"]["quality_severe"], "count", vs)
    add("h004.cost_ratio", "h004 早停/串行成本比",
        v["recomputed"]["cost_ratio"], "ratio", vs)
    add("h004.cost_saving", "h004 降本比例",
        v["recomputed"]["cost_saving"], "ratio", vs)
    add("h004.early_mean_gpu_seconds", "h004 pilot 早停均耗时",
        c["mean_gpu_seconds"], "s/image",
        "runs/h004-bestofn/h004-gate/final/cost_pilot_early_summary.json")
    add("h004.stop_rate", "h004 confirm 首批早停比例",
        q["stop_rate"], "ratio",
        "runs/h004-bestofn/h004-gate/final/quality_confirm_early_summary.json")
    add("h004.mean_generations", "h004 confirm 平均生成数",
        q["mean_generations"], "count",
        "runs/h004-bestofn/h004-gate/final/quality_confirm_early_summary.json")

    # h006 — OOD 20 & perturbation
    o = load("runs/h006/ood_report.json")["summary"]
    os_ = "runs/h006/ood_report.json"
    add("h006.ood_n", "h006 OOD 图纸数", o["n"], "count", os_)
    add("h006.ood_renderable_rate", "h006 OOD 可渲染率",
        o["renderable_rate"], "ratio", os_)
    add("h006.ood_line_f1", "h006 OOD line F1",
        o["line_f1_renderable_mean"], "F1", os_)
    add("h006.ood_text_present_rate", "h006 OOD 文字保留率",
        o["text_present_rate"], "ratio", os_)
    add("h006.ood_token_recall", "h006 OOD token recall",
        o["token_recall_mean"], "recall", os_)
    add("h006.ood_numeric_recall", "h006 OOD numeric recall",
        o["numeric_recall_mean"], "recall", os_)
    p = load("runs/h006/perturbation_report.json")
    ps = "runs/h006/perturbation_report.json"
    sel = p["selection"]["gap_002"]
    add("h006.pert_dup_expected_healthy",
        "扰动集 dup 指标头部组期望健康率",
        sel["dup_seg_len_ratio"]["expected_healthy_mean"], "ratio", ps)
    add("h006.pert_random_expected", "扰动集随机期望健康率",
        sel["random_expect_mean"], "ratio", ps)
    add("h006.pert_argmax_first", "扰动集 selector argmax 顺序红利(正向)",
        sel["baseline_argmax_first_healthy"], "count/36", ps)
    add("h006.pert_argmax_last", "扰动集 selector argmax 顺序红利(反向)",
        sel["baseline_argmax_last_healthy"], "count/36", ps)

    # h005 — RFT & dedup audit
    h5 = load("runs/h005/eval_closeout_1000.json")
    s = h5["summary"]
    h5s = "runs/h005/eval_closeout_1000.json"
    add("h005.base_f1_mean", "h005 base F1", s["base_f1_mean"], "F1", h5s)
    add("h005.rft_f1_mean", "h005 RFT F1", s["rft_f1_mean"], "F1", h5s)
    add("h005.paired_diff_mean", "h005 配对均值差",
        s["paired_diff_mean"], "F1", h5s)
    add("h005.wins", "h005 胜件数", s["wins"], "count", h5s)
    add("h005.losses", "h005 负件数", s["losses"], "count", h5s)
    add("h005.ties", "h005 平件数", s["ties"], "count", h5s)
    add("h005.severe_degradation", "h005 严重退化件数",
        s["severe_degradation"], "count", h5s)
    add("h005.sign_p", "h005 单侧精确符号检验 p",
        s["sign_p"], "p", h5s)
    add("h005.bootstrap_ci95", "h005 bootstrap 95% CI",
        s["bootstrap_ci95"], "F1 range", h5s)
    add("h005.base_renderable_rate", "h005 base 可渲染率",
        s["base_renderable_rate"], "ratio", h5s)
    add("h005.rft_renderable_rate", "h005 RFT 可渲染率",
        s["rft_renderable_rate"], "ratio", h5s)
    add("h005.wilcoxon_p", "h005 Wilcoxon p（补充）",
        s["wilcoxon_p"], "p", h5s)
    add("h005.quality_failures", "h005 质量 Gate 失败项",
        h5["quality_gate_failures"], "list", h5s)
    d = load("runs/h005/dedup_audit_1000.json")
    ds = "runs/h005/dedup_audit_1000.json"
    add("h005.dedup_excluded", "源级去重应排除行数",
        d["counts"]["excluded"], "rows", ds)
    add("h005.dedup_kept", "源级去重应保留行数",
        d["counts"]["kept"], "rows", ds)
    add("h005.dedup_train_rows_in_excluded",
        "训练正样本中来自应排除源的行数",
        d["deviation"]["train_rows_in_excluded"], "rows", ds)

    # h007 — ModelScope HF-entry bench
    bm = load("runs/h007/bench_confirm_modelscope.json")
    bms = "runs/h007/bench_confirm_modelscope.json"
    for key, label, unit in (
            ("n", "bench 样本数", "count"),
            ("n_ok", "bench 成功件数", "count"),
            ("renderable_rate", "bench 可渲染率", "ratio"),
            ("mean_f1_selected", "bench 平均 F1", "F1"),
            ("severe_degradation", "bench 严重退化件数", "count"),
            ("cold_start_seconds", "bench 冷启动（本地快照加载）", "s")):
        add(f"h007.bench.{key}", label, bm[key], unit, bms)
    tp = bm["timings_p50_p95"]
    for stage in ("preprocess_s", "generate_s", "scoring_s", "total_s"):
        add(f"h007.bench.{stage}.p50", f"bench {stage} P50",
            tp[stage]["p50"], "s", bms)
        add(f"h007.bench.{stage}.p95", f"bench {stage} P95",
            tp[stage]["p95"], "s", bms)

    # h008 — structure replay & DXF acceptance
    r = load("runs/h008/structure_replay.json")
    rs = "runs/h008/structure_replay.json"
    pk = r["perturbation_replay"]["summary"]["per_kind"]
    add("h008.replay.clean_new_dup", "扰动回放 clean 新增重复问题",
        pk["clean"]["n_new_duplicate"], "rows", rs)
    add("h008.replay.add_lines_new_dup", "扰动回放 add_lines 新增重复问题",
        pk["add_lines"]["n_new_duplicate"], "rows", rs)
    add("h008.replay.add_lines_f1_1", "扰动回放 add_lines F1=1 仍检出",
        pk["add_lines"]["n_dup_with_gt_f1_eq_1"], "rows", rs)
    add("h008.replay.split_dup_new_dup", "扰动回放 split_dup 新增重复问题",
        pk["split_dup"]["n_new_duplicate"], "rows", rs)
    add("h008.replay.split_dup_f1_1", "扰动回放 split_dup F1=1 仍检出",
        pk["split_dup"]["n_dup_with_gt_f1_eq_1"], "rows", rs)
    add("h008.replay.dup_ratio_max_diff",
        "扰动回放与冻结 dup 列最大差",
        r["perturbation_replay"]["summary"][
            "consistency_vs_h006_dup_ratio"]["max_abs_diff_dup_ratio"],
        "ratio", rs)
    dx = load("runs/h008/dxf_acceptance.json")
    dxs = "runs/h008/dxf_acceptance.json"
    for name in ("known_plate", "geometry", "real_text"):
        cse = dx["cases"][name]
        add(f"h008.dxf.{name}.max_dxf_to_svg",
            f"DXF {name} 回读最大偏差(dxf→svg)",
            cse["verification"]["max_dxf_to_svg_px"], "px", dxs)
        add(f"h008.dxf.{name}.verify_passed",
            f"DXF {name} 回读通过",
            cse["verification"]["passed"], "bool", dxs)
    pa = load("runs/h007/prototype_acceptance.json")
    pas = "runs/h007/prototype_acceptance.json"
    add("h007.proto.geometry_structure",
        "原型 geometry 样例结构问题数",
        pa["cases"]["geometry_pure"]["structure_summary"]["n_issues"],
        "count", pas)
    add("h007.proto.real_text_structure",
        "原型 real_text 样例结构问题数",
        pa["cases"]["real_text_drawing"]["structure_summary"]["n_issues"],
        "count", pas)
    add("h007.proto.dxf_verified",
        "原型 real_text DXF 回读通过",
        pa["cases"]["real_text_drawing"]["dxf_export"][
            "verification_passed"], "bool", pas)

    ledger = {
        "schema": "usvg-report-ledger-v1",
        "generated": "2026-12-17",
        "n_entries": len(entries),
        "entries": entries,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(json.dumps({"out": str(OUT.relative_to(ROOT)),
                      "n_entries": len(entries),
                      "sha256": sha(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
