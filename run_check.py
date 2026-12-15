#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cong cu ra soat textlink bao so voi ke hoach.

Vi du:
    python run_check.py --demo
    python run_check.py --plan ke-hoach.xlsx --deployed doi-tac-bao-cao.xlsx
    python run_check.py --plan ke-hoach.xlsx --deployed ds.xlsx --index serper --render
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from tlcheck.analyzer import Analyzer
from tlcheck.config import load_config
from tlcheck.fetcher import Fetcher
from tlcheck.indexing import IndexChecker, load_manual_index
from tlcheck.loader import load_deployed, load_plan
from tlcheck.reconcile import reconcile
from tlcheck.report import write_excel, write_partner_note
from tlcheck.scope import ScopeProber
from tlcheck.textnorm import url_key


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Rà soát textlink báo đã triển khai so với kế hoạch.",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("--plan", help="File kế hoạch (.xlsx/.csv): Mô tả trước | Từ khóa | Mô tả sau | Dofollow | URL đích | Số link")
    p.add_argument("--deployed", help="File đối tác gửi (.xlsx/.csv): LINK | QUẢNG CÁO (anchor)")
    p.add_argument("--config", help="File cấu hình (mặc định: config.yaml cạnh công cụ)")
    p.add_argument("--out", default="ket-qua", help="Thư mục xuất báo cáo (mặc định: ket-qua)")
    p.add_argument("--index", choices=["none", "serper", "google_cse"],
                   help="Cách kiểm tra index (ghi đè config.yaml)")
    p.add_argument("--index-file", help="File kết quả index bạn tự kiểm tra (cột link + cột index: có/không)")
    p.add_argument("--render", action="store_true",
                   help="Dùng trình duyệt ẩn (Playwright) cho trang không thấy link trong HTML gốc")
    p.add_argument("--no-scope", action="store_true", help="Bỏ qua bước dò phạm vi lặp (nhanh hơn)")
    p.add_argument("--no-dest", action="store_true", help="Bỏ qua bước bấm thử link đích")
    p.add_argument("--workers", type=int, help="Số luồng tải song song")
    p.add_argument("--limit", type=int, help="Chỉ kiểm tra N dòng đầu (chạy thử)")
    p.add_argument("--demo", action="store_true", help="Chạy với dữ liệu mẫu giả lập, không cần mạng")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    if args.workers:
        cfg.raw.setdefault("http", {})["workers"] = args.workers

    manual: dict[str, bool] = {}
    if args.demo:
        from tlcheck.demo import DemoFetcher, build_web, write_sample_inputs
        cfg.raw.setdefault("http", {})["delay"] = 0
        plan_path, dep_path, idx_path = write_sample_inputs(Path(__file__).parent / "samples")
        web, _, _ = build_web()
        fetcher: Fetcher = DemoFetcher(cfg, web)
        manual = load_manual_index(idx_path)
        print("CHẾ ĐỘ DEMO – dùng dữ liệu giả lập trong thư mục samples/\n")
    else:
        if (not args.plan or not args.deployed) and sys.stdin.isatty():
            # che do hoi-dap: keo tha file vao cua so lenh roi Enter
            print("Kéo-thả file vào cửa sổ này rồi nhấn Enter.\n")
            if not args.plan:
                args.plan = input("File KẾ HOẠCH (.xlsx/.csv): ").strip().strip('"').strip("'")
            if not args.deployed:
                args.deployed = input("File DANH SÁCH ĐỐI TÁC GỬI (.xlsx/.csv): ").strip().strip('"').strip("'")
            print()
        if not args.plan or not args.deployed:
            print("Thiếu --plan và --deployed (hoặc dùng --demo để chạy thử).", file=sys.stderr)
            return 2
        plan_path, dep_path = Path(args.plan), Path(args.deployed)
        fetcher = Fetcher(cfg)
        if args.render:
            from tlcheck.render import RenderingFetcher
            fetcher = RenderingFetcher(cfg)
    if args.index_file:
        manual.update(load_manual_index(args.index_file))

    try:
        plan, plan_map = load_plan(plan_path)
        deployed, dep_map = load_deployed(dep_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Lỗi đọc file: {exc}", file=sys.stderr)
        return 2
    if not plan:
        print("File kế hoạch không có dòng hợp lệ nào (cần cột URL đích bắt đầu bằng http).", file=sys.stderr)
        return 2
    if not deployed:
        print("File đối tác không có dòng link nào (cần cột LINK bắt đầu bằng http).", file=sys.stderr)
        return 2
    if args.limit:
        deployed = deployed[: args.limit]

    print(f"Kế hoạch : {plan_path.name} – {len(plan)} dòng, tổng {sum(p.qty for p in plan)} link "
          f"(cột nhận diện: {', '.join(sorted(plan_map))})")
    print(f"Đối tác  : {dep_path.name} – {len(deployed)} link (cột nhận diện: {', '.join(sorted(dep_map))})")
    print(f"Site đích: {', '.join(cfg.target_domains)}")
    off = [p.target_url for p in plan if not cfg.is_target(p.target_url)]
    if off:
        print(f"⚠ {len(off)} URL đích trong kế hoạch không thuộc site đích khai báo trong config.yaml, "
              f"ví dụ: {off[0]}")
    if "anchor_hint" not in dep_map:
        print("⚠ File đối tác không có cột anchor (QUẢNG CÁO) – công cụ sẽ tự lấy link đầu tiên tìm thấy trên mỗi bài.")

    provider = args.index or cfg.index_provider
    index_checker = IndexChecker(cfg, fetcher, manual, provider)
    scope = ScopeProber(cfg, fetcher, enabled=not args.no_scope)
    analyzer = Analyzer(cfg, fetcher, plan, index_checker, scope, check_dest=not args.no_dest)

    t0 = time.time()

    def progress(done: int, total: int, url: str) -> None:
        if done == total or done % 10 == 0 or total <= 30:
            print(f"  [{done}/{total}] {url[:90]}", flush=True)

    print("\nĐang tải và rà soát các bài báo…")
    checks = analyzer.run(deployed, progress)

    print("Đang kiểm tra các trang đích trong kế hoạch…")
    uniq_targets = list(dict.fromkeys(p.target_url for p in plan))
    with ThreadPoolExecutor(max_workers=4) as ex:
        target_res = dict(zip((url_key(u) for u in uniq_targets), ex.map(fetcher.get, uniq_targets)))

    rendered = getattr(fetcher, "rendered", None)
    if hasattr(fetcher, "close"):
        fetcher.close()
    if rendered is not None:
        print(f"Đã mở {rendered} trang bằng trình duyệt ẩn (HTML gốc không có link).")

    stats, sm = reconcile(checks, plan, cfg)

    out_dir = Path(args.out)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    xlsx = write_excel(out_dir / f"bao-cao-textlink-{stamp}.xlsx", checks, stats, sm, cfg,
                       target_res, {"plan": plan_path.name, "deployed": dep_path.name})
    note = write_partner_note(out_dir / f"yeu-cau-doi-tac-{stamp}.md", checks, stats, sm, cfg)

    print(f"\nXong sau {time.time() - t0:.0f} giây.")
    print("─" * 62)
    print(f"  Kế hoạch {sm.plan_total} link | đối tác báo {sm.reported} | HỢP LỆ {sm.valid} "
          f"({sm.valid - sm.plan_total:+d})")
    print(f"  Giữ {sm.keep} | Sửa {sm.fix} | Gỡ {sm.remove} | Không có link {sm.readd} | "
          f"Bỏ bớt {sm.trim} | Cần bù {sm.shortage_total}")
    print(f"  Ngoài kế hoạch {sm.off_plan} | Trùng {sm.duplicates} | Kiểm tra tay {sm.manual} | "
          f"Index chưa kiểm tra {sm.index_unknown}")
    print("─" * 62)
    print(f"  Báo cáo Excel     : {xlsx}")
    print(f"  Nội dung gửi đối tác: {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
