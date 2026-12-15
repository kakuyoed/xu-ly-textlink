# -*- coding: utf-8 -*-
"""Doc va bao boc file config.yaml."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .textnorm import loose_key, registrable_domain

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


@dataclass
class Config:
    raw: dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------- domains --
    @property
    def target_domain(self) -> str:
        return registrable_domain(self.raw.get("target_domain") or "")

    @property
    def target_domains(self) -> list[str]:
        out = [self.target_domain]
        for d in self.raw.get("extra_target_domains") or []:
            rd = registrable_domain(d)
            if rd and rd not in out:
                out.append(rd)
        return [d for d in out if d]

    def is_target(self, url: str | None) -> bool:
        return registrable_domain(url) in self.target_domains

    # --------------------------------------------------------------- topic --
    @property
    def topic_core(self) -> list[str]:
        return [loose_key(k) for k in (self.raw.get("topic", {}).get("core") or [])]

    @property
    def topic_related(self) -> list[str]:
        return [loose_key(k) for k in (self.raw.get("topic", {}).get("related") or [])]

    @property
    def topic_toxic(self) -> list[str]:
        return [loose_key(k) for k in (self.raw.get("topic", {}).get("toxic") or [])]

    def topic_display(self, key: str) -> str:
        """Tra lai tu khoa nhu ban viet trong config (co dau) tu khoa da bo dau."""
        t = self.raw.get("topic", {})
        for grp in ("core", "related", "toxic"):
            for k in t.get(grp) or []:
                if loose_key(k) == key:
                    return str(k)
        return key

    @property
    def min_relevant(self) -> float:
        return float(self.raw.get("topic", {}).get("min_relevant", 40))

    @property
    def good_relevant(self) -> float:
        return float(self.raw.get("topic", {}).get("good_relevant", 65))

    # ---------------------------------------------------------- media tier --
    def tier_of(self, url_or_domain: str | None) -> int:
        """1 = bao lon, 2 = bao chuyen nganh/dia phuong, 3 = trang tong hop/chua phan loai."""
        dom = registrable_domain(url_or_domain)
        tiers = self.raw.get("media_tiers") or {}
        for lvl, key in ((1, "tier1"), (2, "tier2"), (3, "tier3")):
            for d in tiers.get(key) or []:
                if registrable_domain(d) == dom:
                    return lvl
        return 3

    def tier_label(self, url_or_domain: str | None) -> str:
        dom = registrable_domain(url_or_domain)
        tiers = self.raw.get("media_tiers") or {}
        known = any(
            registrable_domain(d) == dom
            for key in ("tier1", "tier2", "tier3")
            for d in (tiers.get(key) or [])
        )
        if not known:
            return "Chưa phân loại"
        return {1: "Tier 1 – Báo lớn", 2: "Tier 2 – Báo chuyên ngành/địa phương",
                3: "Tier 3 – Trang tổng hợp/PR"}[self.tier_of(dom)]

    # --------------------------------------------------------------- rules --
    def rule(self, name: str, default: Any = None) -> Any:
        return (self.raw.get("rules") or {}).get(name, default)

    def http(self, name: str, default: Any = None) -> Any:
        return (self.raw.get("http") or {}).get(name, default)

    # --------------------------------------------------------------- index --
    @property
    def index_provider(self) -> str:
        return str((self.raw.get("index_check") or {}).get("provider", "none")).lower()


def load_config(path: str | os.PathLike | None = None) -> Config:
    p = Path(path) if path else DEFAULT_CONFIG_PATH
    if not p.exists():
        raise FileNotFoundError(f"Không tìm thấy file cấu hình: {p}")
    with open(p, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return Config(raw=data)
