# -*- coding: utf-8 -*-
"""In ket qua demo ra man hinh de doi chieu bang mat."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tlcheck.analyzer import Analyzer
from tlcheck.config import load_config
from tlcheck.demo import DemoFetcher, build_web, write_sample_inputs
from tlcheck.indexing import IndexChecker, load_manual_index
from tlcheck.loader import load_deployed, load_plan
from tlcheck.reconcile import reconcile
from tlcheck.scope import ScopeProber


def run():
    cfg = load_config()
    cfg.raw["http"]["delay"] = 0
    plan_p, dep_p, idx_p = write_sample_inputs(Path(__file__).resolve().parent.parent / "samples")
    web, _, _ = build_web()
    f = DemoFetcher(cfg, web)
    plan, _ = load_plan(plan_p)
    dep, _ = load_deployed(dep_p)
    an = Analyzer(cfg, f, plan, IndexChecker(cfg, f, load_manual_index(idx_p), "none"), ScopeProber(cfg, f))
    checks = an.run(dep)
    stats, sm = reconcile(checks, plan, cfg)
    return cfg, plan, checks, stats, sm


if __name__ == "__main__":
    cfg, plan, checks, stats, sm = run()
    for c in checks:
        lk = c.link
        print(f"#{c.row.stt:>2} {c.domain:<28} http={c.fetch.status:<3} idx={c.index.status:<14} "
              f"KH={c.plan.stt if c.plan else '-':<2} act={c.action:<20} q={c.quality:>3}{c.grade} "
              f"| {lk.placement if lk else 'KHÔNG LINK':<28} | topic={c.topic.score:>3} {c.topic.label}"
              f" | scope={c.scope.label}")
        codes = ",".join(f"{i.code}" for i in c.issues)
        if codes:
            print(f"     └ {codes}")
    print()
    for s in stats:
        print(f"KH{s.plan.stt} qty={s.plan.qty} báo={s.reported} thấy={s.found} hợp lệ={s.valid} "
              f"gỡ={s.to_remove} chưa gắn={s.not_placed} thiếu={s.shortage} dư={s.surplus} "
              f"trim={s.trim} bù mới={s.extra_new} → {s.status} | {s.request}  [{s.plan.keyword}]")
