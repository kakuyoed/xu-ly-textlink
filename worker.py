#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""May chay phia sau cho giao dien web.

Nhan 1 "luot kiem tra" (job) dang JSON -> chay bo may ra soat -> xuat cac file JSON
de nap vao kho du lieu cua trang web (moi file la 1 document).

    python worker.py run --job job.json --out out/<job_id>
    python worker.py run --demo --job-id mau --out out/mau
    python worker.py assemble --docs a.json b.jsonl --out job.json     (ghep document tu kho du lieu)
    python worker.py domains --job job.json                             (liet ke ten mien can truy cap)
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from tlcheck.analyzer import Analyzer, LinkCheck
from tlcheck.config import Config, load_config
from tlcheck.fetcher import Fetcher
from tlcheck.indexing import IndexChecker
from tlcheck.loader import DeployedRow, PlanRow
from tlcheck.reconcile import PlanStat, Summary, reconcile
from tlcheck.report import ISSUE_LABELS, _conclusions, _http_text, write_excel, write_partner_note
from tlcheck.scope import ScopeProber
from tlcheck.textnorm import clean_space, nfc, registrable_domain, url_key

CHUNK_CHECKS = 40          # so link moi document ket qua
CHUNK_B64 = 180_000        # so ky tu base64 moi document file Excel


# --------------------------------------------------------------------------- #
def _s(v) -> str:
    return clean_space(nfc("" if v is None else str(v)))


def build_config(job_cfg: dict | None) -> Config:
    """Cau hinh mac dinh (config.yaml) + phan nguoi dung nhap tren giao dien."""
    cfg = load_config()
    raw = copy.deepcopy(cfg.raw)
    j = job_cfg or {}
    if j.get("targetDomain"):
        raw["target_domain"] = registrable_domain(_s(j["targetDomain"]))
    topic = raw.setdefault("topic", {})
    for key, name in (("topicCore", "core"), ("topicRelated", "related"), ("topicToxic", "toxic")):
        vals = [_s(x) for x in (j.get(key) or []) if _s(x)]
        if vals:
            topic[name] = vals
    tiers = raw.setdefault("media_tiers", {})
    for key, name in (("tier1", "tier1"), ("tier2", "tier2"), ("tier3", "tier3")):
        if key in j and isinstance(j[key], list):
            tiers[name] = [registrable_domain(_s(x)) for x in j[key] if _s(x)]
    rules = raw.setdefault("rules", {})
    if j.get("overTolerance") is not None:
        try:
            rules["over_tolerance"] = max(0, int(j["overTolerance"]))
        except (TypeError, ValueError):
            pass
    return Config(raw=raw)


def rows_from_job(job: dict) -> tuple[list[PlanRow], list[DeployedRow]]:
    plan: list[PlanRow] = []
    for i, r in enumerate(job.get("plan") or [], 1):
        url = _s(r.get("target_url"))
        if not url.lower().startswith(("http://", "https://")):
            continue
        try:
            qty = max(1, int(float(r.get("qty") or 1)))
        except (TypeError, ValueError):
            qty = 1
        plan.append(PlanRow(stt=_s(r.get("stt")) or str(i), desc_before=_s(r.get("desc_before")),
                            keyword=_s(r.get("keyword")), desc_after=_s(r.get("desc_after")),
                            dofollow=r.get("dofollow", True) is not False, target_url=url, qty=qty,
                            source_row=i))
    dep: list[DeployedRow] = []
    for i, r in enumerate(job.get("deployed") or [], 1):
        url = _s(r.get("article_url"))
        if not url.lower().startswith(("http://", "https://")):
            continue
        dep.append(DeployedRow(stt=_s(r.get("stt")) or str(i), article_url=url,
                               anchor_hint=_s(r.get("anchor_hint")),
                               target_url_hint=_s(r.get("target_url_hint")), source_row=i))
    return plan, dep


# --------------------------------------------------------------------------- #
def check_to_dict(c: LinkCheck) -> dict:
    fr, pg, lk, pl = c.fetch, c.page, c.link, c.plan
    return {
        "stt": c.row.stt, "url": c.row.article_url, "domain": c.domain,
        "tier": c.tier, "tierLabel": c.tier_label,
        "http": _http_text(fr), "chain": fr.chain_text if fr else "",
        "finalUrl": fr.final_url if (fr and fr.redirected_elsewhere) else "",
        "index": c.index.status, "indexDetail": c.index.detail, "indexQuery": c.index.query_url,
        "hasLink": lk is not None,
        "anchorReported": c.row.anchor_hint, "anchor": lk.anchor if lk else "",
        "planStt": pl.stt if pl else "", "planKeyword": pl.keyword if pl else "",
        "anchorStatus": c.anchor_status,
        "anchorSim": round(c.anchor_sim * 100) if (lk is not None and pl is not None) else None,
        "target": lk.target_url if lk else "", "planTarget": pl.target_url if pl else "",
        "targetOk": c.target_ok, "destNote": c.dest_note,
        "rel": ("nofollow" if lk.nofollow else "dofollow") if lk else "",
        "relRaw": lk.rel if lk else "",
        "placement": lk.placement if lk else "", "placementPath": lk.placement_path if lk else "",
        "before": lk.context_before if lk else "", "after": lk.context_after if lk else "",
        "contextStatus": c.context_status, "natural": c.natural,
        "scope": c.scope.label if lk else "", "scopeDetail": c.scope.detail if lk else "",
        "title": pg.title if pg else "", "category": pg.category if pg else "",
        "topicScore": c.topic.score if pg else None, "topicLabel": c.topic.label if pg else "",
        "topicExplain": c.topic.explain if pg else "",
        "outbound": pg.outbound_in_content if pg else None,
        "quality": c.quality if lk is not None else None, "grade": c.grade,
        "action": c.action, "actionDetail": c.action_detail,
        "issues": [{"code": i.code, "sev": i.severity, "text": i.text,
                    "label": ISSUE_LABELS.get(i.code, i.code)} for i in c.issues],
    }


def stat_to_dict(st: PlanStat) -> dict:
    p = st.plan
    return {"stt": p.stt, "before": p.desc_before, "keyword": p.keyword, "after": p.desc_after,
            "dofollow": p.dofollow, "target": p.target_url, "qty": p.qty,
            "reported": st.reported, "found": st.found, "valid": st.valid, "remove": st.to_remove,
            "notPlaced": st.not_placed, "fix": st.need_fix, "unverified": st.unverified,
            "shortage": st.shortage, "surplus": st.surplus, "trim": st.trim,
            "status": st.status, "request": st.request,
            "articles": [c.row.stt for c in st.checks]}


def summary_to_dict(sm: Summary) -> dict:
    return {"planTotal": sm.plan_total, "planRows": sm.plan_rows, "reported": sm.reported,
            "uniqueArticles": sm.unique_articles, "httpOk": sm.http_ok, "linkFound": sm.link_found,
            "valid": sm.valid, "keep": sm.keep, "fix": sm.fix, "remove": sm.remove,
            "readd": sm.readd, "trim": sm.trim, "manual": sm.manual, "offPlan": sm.off_plan,
            "duplicates": sm.duplicates, "shortage": sm.shortage_total, "surplus": sm.surplus_total,
            "indexed": sm.indexed, "indexUnknown": sm.index_unknown, "indexBad": sm.index_bad,
            "tolerance": sm.tolerance}


# --------------------------------------------------------------------------- #
def run_job(job: dict, out_dir: Path, demo: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    job_id = _s(job.get("id")) or "job"
    cfg = build_config(job.get("config"))
    jc = job.get("config") or {}

    manual: dict[str, bool] = {}
    if demo:
        from tlcheck.demo import PLAN, DemoFetcher, build_web
        web, rows, idx = build_web()
        cfg.raw.setdefault("http", {})["delay"] = 0
        fetcher: Fetcher = DemoFetcher(cfg, web)
        manual = {url_key(u): v for u, v in idx.items()}
        job = dict(job)
        job["plan"] = [{"stt": p[0], "desc_before": p[1], "keyword": p[2], "desc_after": p[3],
                        "dofollow": bool(p[4]), "target_url": p[5], "qty": p[6]} for p in PLAN]
        job["deployed"] = [{"stt": i, "article_url": u, "anchor_hint": a}
                           for i, (u, a) in enumerate(rows, 1)]
    else:
        fetcher = Fetcher(cfg)
    for u, v in (job.get("manualIndex") or {}).items():
        manual[url_key(u)] = bool(v)

    plan, deployed = rows_from_job(job)
    if not plan:
        raise ValueError("Kế hoạch không có dòng hợp lệ (cần URL đích bắt đầu bằng http).")
    if not deployed:
        raise ValueError("Danh sách đối tác không có link hợp lệ.")
    if not jc.get("targetDomain"):
        # tu suy ra site dich tu ke hoach
        doms = [registrable_domain(p.target_url) for p in plan]
        cfg.raw["target_domain"] = max(set(doms), key=doms.count)

    analyzer = Analyzer(cfg, fetcher, plan,
                        IndexChecker(cfg, fetcher, manual, cfg.index_provider),
                        ScopeProber(cfg, fetcher, enabled=jc.get("checkScope", True) is not False),
                        check_dest=jc.get("checkDest", True) is not False)

    def progress(done: int, total: int, url: str) -> None:
        if done == total or done % 10 == 0:
            print(f"[{done}/{total}] {url[:80]}", flush=True)

    checks = analyzer.run(deployed, progress)
    uniq = list(dict.fromkeys(p.target_url for p in plan))
    with ThreadPoolExecutor(max_workers=4) as ex:
        targets = dict(zip((url_key(u) for u in uniq), ex.map(fetcher.get, uniq)))
    stats, sm = reconcile(checks, plan, cfg)

    # ---- file Excel + noi dung gui doi tac (dung lai bo xuat bao cao san co)
    with tempfile.TemporaryDirectory() as tmp:
        xlsx = write_excel(Path(tmp) / "r.xlsx", checks, stats, sm, cfg, targets,
                           {"plan": _s(job.get("planName")) or "kế hoạch",
                            "deployed": _s(job.get("deployedName")) or "danh sách đối tác"})
        note = write_partner_note(Path(tmp) / "r.md", checks, stats, sm, cfg).read_text(encoding="utf-8")
        b64 = base64.b64encode(xlsx.read_bytes()).decode("ascii")

    manifest: list[dict] = []

    def emit(name: str, path: str, data: dict, op: str = "set") -> None:
        f = out_dir / name
        f.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        manifest.append({"op": op, "path": path, "file": str(f.resolve()), "bytes": f.stat().st_size})

    base = f"jobs/{job_id}"
    cds = [check_to_dict(c) for c in checks]
    n_chunks = 0
    for i in range(0, len(cds), CHUNK_CHECKS):
        emit(f"res-c{n_chunks:03d}.json", f"{base}/results/c{n_chunks:03d}",
             {"idx": n_chunks, "checks": cds[i:i + CHUNK_CHECKS]})
        n_chunks += 1

    tgt = []
    for p_url in uniq:
        r = targets.get(url_key(p_url))
        tgt.append({"url": p_url, "http": _http_text(r) if r else "",
                    "final": r.final_url if (r and r.redirected_elsewhere) else ""})
    emit("res-meta.json", f"{base}/results/meta",
         {"planStats": [stat_to_dict(s) for s in stats], "targets": tgt, "note": note,
          "targetDomain": cfg.target_domain})

    parts = [b64[i:i + CHUNK_B64] for i in range(0, len(b64), CHUNK_B64)]
    for i, part in enumerate(parts):
        emit(f"file-x{i:02d}.json", f"{base}/files/x{i:02d}", {"idx": i, "b64": part})

    job_update = {
        "status": "done", "finishedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": summary_to_dict(sm), "conclusions": _conclusions(sm, stats),
        "resultChunks": n_chunks, "fileChunks": len(parts), "targetDomain": cfg.target_domain,
        "planCount": len(plan), "deployedCount": len(deployed), "error": "",
    }
    emit("job-update.json", base, job_update, op="merge")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"summary": job_update["summary"], "files": len(manifest), "out": str(out_dir)}


# --------------------------------------------------------------------------- #
def _load_docs(paths: list[str]) -> list[dict]:
    """Doc cac document luu tu kho du lieu (JSON don hoac moi dong 1 JSON)."""
    docs: list[dict] = []
    for p in paths:
        text = Path(p).read_text(encoding="utf-8").strip()
        if not text:
            continue
        try:
            obj = json.loads(text)
            items = obj if isinstance(obj, list) else [obj]
        except json.JSONDecodeError:
            items = [json.loads(line) for line in text.splitlines() if line.strip().startswith("{")]
        for it in items:
            if isinstance(it, dict):
                docs.append(it.get("data", it) if isinstance(it.get("data"), dict) else it)
    return docs


def assemble(paths: list[str]) -> dict:
    job: dict = {"plan": [], "deployed": []}
    chunks: dict[str, list[tuple[int, list]]] = {"plan": [], "deployed": []}
    for d in _load_docs(paths):
        kind = d.get("kind")
        if kind in chunks and isinstance(d.get("rows"), list):
            chunks[kind].append((int(d.get("idx", 0)), d["rows"]))
        elif "config" in d or "status" in d:
            for k in ("id", "name", "config", "planName", "deployedName", "manualIndex"):
                if k in d:
                    job[k] = d[k]
    for kind, parts in chunks.items():
        for _, rows in sorted(parts, key=lambda t: t[0]):
            job[kind].extend(rows)
    return job


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--job")
    r.add_argument("--job-id")
    r.add_argument("--out", required=True)
    r.add_argument("--demo", action="store_true")
    a = sub.add_parser("assemble")
    a.add_argument("--docs", nargs="+", required=True)
    a.add_argument("--out", required=True)
    d = sub.add_parser("domains")
    d.add_argument("--job", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "assemble":
        job = assemble(args.docs)
        Path(args.out).write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        print(f"job {job.get('id')}: {len(job['plan'])} dòng kế hoạch, {len(job['deployed'])} link")
        return 0
    if args.cmd == "domains":
        job = json.loads(Path(args.job).read_text(encoding="utf-8"))
        hosts = set()
        from urllib.parse import urlsplit
        for r_ in job.get("deployed") or []:
            hosts.add((urlsplit(_s(r_.get("article_url"))).hostname or "").lower())
        for r_ in job.get("plan") or []:
            hosts.add((urlsplit(_s(r_.get("target_url"))).hostname or "").lower())
        print("\n".join(sorted(h for h in hosts if h)))
        return 0

    job = json.loads(Path(args.job).read_text(encoding="utf-8")) if args.job else {}
    if args.job_id:
        job["id"] = args.job_id
    try:
        res = run_job(job, Path(args.out), demo=args.demo)
    except ValueError as exc:
        print(f"LỖI: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
