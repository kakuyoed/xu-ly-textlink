# -*- coding: utf-8 -*-
"""Kiem thu tu dong.  Chay:  python -m pytest tests -q"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dump_demo import run  # noqa: E402
from tlcheck.config import load_config  # noqa: E402
from tlcheck.extractor import (PL_FOOTER, PL_IN_LINE, PL_IN_TEXT, PL_SIDEBAR,  # noqa: E402
                               parse_page)
from tlcheck.loader import load_deployed, load_plan  # noqa: E402
from tlcheck.textnorm import norm_url, registrable_domain, similarity, url_key  # noqa: E402


@pytest.fixture(scope="module")
def demo():
    cfg, plan, checks, stats, sm = run()
    by_dom = {}
    for c in checks:
        by_dom.setdefault(c.domain, []).append(c)
    return cfg, plan, checks, {s.plan.stt: s for s in stats}, sm, by_dom


# ------------------------------------------------------------------ textnorm
def test_url_normalisation():
    assert url_key("http://www.TechSouth.vn/esco-la-gi/?utm_source=bao#x") == "techsouth.vn/esco-la-gi"
    assert url_key("https://techsouth.vn") == url_key("https://techsouth.vn/")
    assert norm_url("//techsouth.vn/a/") == "https://techsouth.vn/a"
    assert registrable_domain("https://m.baocantho.com.vn/x.html") == "baocantho.com.vn"
    assert registrable_domain("https://sohuutritue.net.vn/") == "sohuutritue.net.vn"


def test_anchor_similarity_thresholds():
    # khac dau cau / thieu dau tieng Viet / NFD van la mot
    assert similarity("Đèn năng lượng mặt trời loại nào tốt ?", "Đèn năng lượng mặt trời loại nào tốt") == 1.0
    assert similarity("Lắp điện mặt trời", "lap dien mat troi") == 1.0
    # hai tu khoa SEO khac nhau KHONG duoc coi la khop mot phan (nguong 0.85)
    assert similarity("Lắp điện mặt trời", "Lắp điện năng lượng mặt trời") < 0.85
    assert similarity("Điện mặt trời Vũng Tàu", "Điện năng lượng mặt trời Vũng Tàu") < 0.85
    assert similarity("Công ty lắp đặt điện mặt trời", "Công ty lắp điện mặt trời uy tín") < 0.85


# -------------------------------------------------------------------- loader
def test_loader_detects_vietnamese_headers(tmp_path):
    plan = tmp_path / "kh.csv"
    plan.write_text(
        "Kế hoạch textlink,,,,,,\n"
        "STT,Mô tả trước,Từ khóa,Mô tả sau,Dofollow,URL đích,Số link: 250\n"
        "1,,Công ty điện mặt trời,Tech South,1,https://techsouth.vn/,4.0\n"
        "2,Chi phí,Lắp điện mặt trời,tại Tech South,0,https://techsouth.vn/bang-gia/,3\n"
        ",,,,,,\n", encoding="utf-8-sig")
    rows, mapping = load_plan(plan)
    assert set(mapping) >= {"desc_before", "keyword", "desc_after", "dofollow", "target_url", "qty"}
    assert [r.qty for r in rows] == [4, 3]
    assert rows[0].dofollow is True and rows[1].dofollow is False
    assert rows[1].desc_before == "Chi phí" and rows[1].desc_after == "tại Tech South"

    dep = tmp_path / "ds.csv"
    dep.write_text("###,LINK,QUẢNG CÁO\n1,https://1thegioi.vn/a-260221.html,Kinh nghiệm mua đèn\n"
                   "2,khong-phai-link,abc\n", encoding="utf-8")
    drows, dmap = load_deployed(dep)
    assert len(drows) == 1 and drows[0].stt == "1"
    assert drows[0].anchor_hint == "Kinh nghiệm mua đèn" and "anchor_hint" in dmap


# ----------------------------------------------------------------- extractor
def test_extractor_placement_and_context():
    cfg = load_config()
    html = """<html><head><title>Điện gió</title><meta name="robots" content="noindex, nofollow"></head><body>
    <div class="detail-content"><p>Điện gió và năng lượng tái tạo đang phát triển mạnh tại Việt Nam trong nhiều năm.</p>
    <p>Nhiều hộ dân chọn giải pháp <a href="https://techsouth.vn/a/">Điện mặt trời</a> để tiết kiệm chi phí.</p>
    <p><a href="https://techsouth.vn/b/">Dòng riêng</a></p></div>
    <aside><a href="/out?u=https%3A%2F%2Ftechsouth.vn%2Fc%2F">Qua trung gian</a></aside>
    <footer><a href="https://techsouth.vn/d/"><img src="x.png" alt="Logo"></a></footer></body></html>""".encode()
    page = parse_page(html, "https://bao.vn/bai-123456.html", cfg)
    got = {l.target_key: l for l in page.target_links}
    assert got["techsouth.vn/a"].placement == PL_IN_TEXT
    assert got["techsouth.vn/a"].context_before.endswith("chọn giải pháp")
    assert got["techsouth.vn/a"].context_after.startswith("để tiết kiệm")
    assert got["techsouth.vn/b"].placement == PL_IN_LINE
    assert got["techsouth.vn/c"].placement == PL_SIDEBAR and got["techsouth.vn/c"].via_redirect
    assert got["techsouth.vn/d"].placement == PL_FOOTER and got["techsouth.vn/d"].is_image
    assert page.noindex and all(l.nofollow for l in page.target_links)   # meta nofollow ca trang


# ------------------------------------------------------------- toan bo luong
def _one(by_dom, domain, i=0):
    return by_dom[domain][i]


@pytest.mark.parametrize("domain,idx,action,code", [
    ("kinhtemoitruong.vn", 0, "GIỮ", None),
    ("baodansinh.vn", 0, "GỠ & BÙ", "HTTP_404"),
    ("petrotimes.vn", 0, "SỬA", "WRONG_ANCHOR"),
    ("vietnamfinance.vn", 0, "SỬA", "NOFOLLOW"),
    ("theleader.vn", 0, "SỬA", "WRONG_TARGET"),
    ("markettimes.vn", 0, "GẮN LẠI / BÙ", "NO_LINK"),
    ("keobong88.vn", 0, "GỠ", "TOPIC_TOXIC"),
    ("diendandoanhnghiep.vn", 0, "GỠ & BÙ", "NOINDEX"),
    ("vietnambiz.vn", 0, "GỠ", "REDIRECTED"),
    ("tapchicongthuong.vn", 0, "GỠ & BÙ", "HIDDEN"),
    ("tintuctonghop24h.vn", 0, "GỠ", "TOPIC_OFF"),
    ("tintuctonghop24h.vn", 1, "GỠ & BÙ", "NOT_INDEXED"),
    ("baodautu.vn", 0, "XÁC NHẬN LẠI", "OFF_PLAN"),
    ("cafef.vn", 0, "KIỂM TRA TAY", "HTTP_BLOCKED"),
    ("vneconomy.vn", 0, "KIỂM TRA TAY", "NO_LINK_JS"),
    ("nangluongvietnam.vn", 1, "GIỮ", "REDIRECT_MOVED"),
])
def test_demo_verdicts(demo, domain, idx, action, code):
    c = _one(demo[5], domain, idx)
    assert c.action == action, f"{domain}: {c.action} | {c.issue_text}"
    if code:
        assert c.has(code), f"{domain}: thiếu mã {code} | {[i.code for i in c.issues]}"


def test_demo_quantities(demo):
    stats = demo[3]
    assert stats["1"].shortage == 1                       # 1 dat + 1 bai 404
    assert stats["2"].shortage == 0 and stats["2"].need_fix == 1
    assert stats["3"].shortage == 1 and stats["3"].not_placed == 1
    assert stats["4"].shortage == 1 and stats["4"].to_remove == 2
    assert stats["5"].surplus == 1 and stats["5"].trim == 0  # du 1 -> chap nhan
    assert stats["6"].surplus == 4 and stats["6"].trim == 4  # du 4 (>3) -> bo bot
    assert stats["7"].surplus == 2 and stats["7"].trim == 0  # du 2 -> chap nhan
    assert stats["8"].shortage == 2 and stats["8"].to_remove == 3


def test_trim_keeps_best_quality(demo):
    checks = demo[2]
    p6 = [c for c in checks if c.plan is not None and c.plan.stt == "6" and c.counts_as_delivered]
    kept = [c for c in p6 if c.action == "GIỮ"]
    trimmed = [c for c in p6 if c.action == "BỎ BỚT (dư)"]
    assert len(kept) == 2 and len(trimmed) == 4
    assert min(c.quality for c in kept) >= max(c.quality for c in trimmed)


def test_duplicate_and_scope(demo):
    checks, by_dom = demo[2], demo[5]
    assert checks[-1].action == "BỎ DÒNG TRÙNG"
    assert _one(by_dom, "sohuutritue.net.vn").scope.label.startswith("Sitewide")
    assert _one(by_dom, "1thegioi.vn").scope.label == "Chỉ trang này"
    assert _one(by_dom, "1thegioi.vn").link.placement == PL_SIDEBAR


def test_reports_written(demo, tmp_path):
    from tlcheck.report import write_excel, write_partner_note
    import openpyxl
    cfg, plan, checks, stats, sm, _ = demo
    x = write_excel(tmp_path / "r.xlsx", checks, list(stats.values()), sm, cfg)
    n = write_partner_note(tmp_path / "r.md", checks, list(stats.values()), sm, cfg)
    wb = openpyxl.load_workbook(x)
    assert wb.sheetnames[:3] == ["Tổng quan", "Chi tiết link", "Đối chiếu kế hoạch"]
    assert wb["Chi tiết link"].max_row == len(checks) + 1
    assert "Tổng hợp số lượng cần bù" in n.read_text(encoding="utf-8")


def test_textlink_block_items_have_own_context():
    """Cau truc khoi textlink thuc te (1thegioi.vn): moi link nam trong 1 <span id=...> rieng,
    co the kem mo ta truoc/sau. Ngu canh cua link nay khong duoc lay chu cua link ben canh."""
    cfg = load_config()
    html = """<html><head><title>Điện gió ngoài khơi</title></head><body>
    <div class="detail-content"><p>Điện gió ngoài khơi và năng lượng tái tạo là hướng đi tất yếu của ngành
    năng lượng Việt Nam trong nhiều năm tới theo quy hoạch điện.</p></div>
    <div class="l-sidebar"><div id="linktop-box"><div class="boxLinktop">
      <span id="lt-item-1"> <a href="https://techsouth.vn/kinh-nghiem/" target="_blank">Kinh nghiệm mua đèn</a> </span>
      <span id="lt-item-2">Chọn <a href="https://techsouth.vn/pin/">pin năng lượng mặt trời</a> phù hợp</span>
      <span id="lt-item-3">Dịch vụ <a href="https://khac.vn/x">khác</a></span>
    </div></div></div></body></html>""".encode()
    page = parse_page(html, "https://bao.vn/bai-260221.html", cfg)
    got = {l.target_key: l for l in page.target_links}
    a, b = got["techsouth.vn/kinh-nghiem"], got["techsouth.vn/pin"]
    assert a.placement == PL_SIDEBAR and a.new_tab
    assert (a.context_before, a.context_after) == ("", "")
    assert (b.context_before, b.context_after) == ("Chọn", "phù hợp")


def test_responsive_hidden_class_is_not_hidden_link():
    from tlcheck.extractor import _hidden
    from bs4 import BeautifulSoup
    soup = BeautifulSoup('<body><aside class="hidden md:flex"><a id="x" href="https://techsouth.vn/">a</a></aside>'
                         '<div class="d-none d-lg-block"><a id="y" href="https://techsouth.vn/">b</a></div>'
                         '<div class="hidden"><a id="z" href="https://techsouth.vn/">c</a></div></body>', "lxml")
    assert _hidden(soup.find(id="x"))[0] is False
    assert _hidden(soup.find(id="y"))[0] is False
    assert _hidden(soup.find(id="z"))[0] is True

