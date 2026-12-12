# -*- coding: utf-8 -*-
"""Unified Xiaovmao (小V猫) publication validator, flattener, and in-place short-number renamer.

Follows 剪辑工作流约定.md:
- 03-成片 stays flat (no per-video subdirectories, no non-publication files).
- Each MP4 has a matching UTF-8 TXT with the same stem.
- Short-number conversion happens in-place inside 03-成片 (never creates 04-发布)
  and records mapping in 工程/发布短号映射.json.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from pipeline_core import save

TOURISM_FORBIDDEN = ("周边游", "旅游", "旅行")
CTA_FORBIDDEN = (
    "点赞", "点个赞", "点爱心", "点个爱心", "大拇指", "预约",
    "私信", "关注", "评论", "咨询", "点击", "艾特", "主页",
)
PRICE_WORDS = ("块钱", "价格", "报价", "特价", "优惠")
PRICE_PATTERN = re.compile(r"\d+\s*元")
SILAPU_PACKAGE_FORBIDDEN = (
    "三餐", "正餐", "早餐", "两早", "一早", "全包", "免费", "停车", "送水果",
)
TAG_PATTERN = re.compile(r"#[^\s#]+")


def normalize_text(text: str) -> str:
    return re.sub(r"[\W_]+", "", text)


def detect_brand(batch_dir: Path, brand: str) -> str:
    if brand != "auto":
        return brand
    name = batch_dir.name
    if "斯拉普" in name or "思拉堡" in name:
        return "斯拉普"
    if "龙门汤" in name:
        return "龙门汤"
    return "generic"


def parse_batch_date(batch_dir: Path) -> str:
    date = batch_dir.name.split("-", 1)[0]
    if not re.fullmatch(r"\d{6}", date):
        raise ValueError(f"批次目录需要以六位日期 YYMMDD 开头：{batch_dir}")
    datetime.strptime(date, "%y%m%d")
    return date


def flatten_delivery(batch_dir: Path, dry_run: bool = False) -> int:
    delivery = batch_dir / "03-成片"
    if not delivery.is_dir():
        raise ValueError(f"找不到 03-成片 目录：{delivery}")
    subdirs = sorted(p for p in delivery.iterdir() if p.is_dir())
    moved = 0
    for sub in subdirs:
        items = list(sub.iterdir())
        for f in items:
            if not f.is_file() or f.suffix.lower() not in (".mp4", ".txt"):
                raise ValueError(f"子目录含非发布文件，未自动移动：{f}")
            dest = delivery / f.name
            if dest.exists():
                raise ValueError(f"根目录已存在同名文件：{dest}")
        if not dry_run:
            for f in items:
                f.rename(delivery / f.name)
            sub.rmdir()
        moved += len(items)
    return moved


def collect_flat_pairs(delivery: Path, date: str):
    """Collect and structurally verify flat MP4/TXT pairs under 03-成片."""
    errors = []
    if not delivery.is_dir():
        return [], [f"找不到 03-成片 目录：{delivery}"]

    subdirs = [p.name for p in delivery.iterdir() if p.is_dir()]
    if subdirs:
        errors.append(f"03-成片 下存在子目录（应平铺无子目录，可先运行 flatten）：{subdirs[:5]}")

    mp4s = {}
    txts = {}
    others = []
    for p in sorted(delivery.iterdir()):
        if p.is_dir():
            continue
        suf = p.suffix.lower()
        if suf == ".mp4":
            mp4s[p.stem] = p
        elif suf == ".txt":
            txts[p.stem] = p
        else:
            others.append(p.name)

    if others:
        errors.append(f"03-成片 下存在非发布文件：{others[:10]}")

    only_mp4 = sorted(set(mp4s) - set(txts))
    only_txt = sorted(set(txts) - set(mp4s))
    if only_mp4:
        errors.append(f"缺少同名简介 TXT（{len(only_mp4)} 条）：{only_mp4[:5]}")
    if only_txt:
        errors.append(f"缺少同名视频 MP4（{len(only_txt)} 条）：{only_txt[:5]}")

    short_day = date[-2:]
    full_re = re.compile(rf"^({date}-(\d{{3,}}))-(.+)$")
    short_re = re.compile(rf"^({short_day}(\d{{3,}}))-(.+)$")

    pairs = []
    for stem in sorted(set(mp4s) & set(txts)):
        m_full = full_re.fullmatch(stem)
        m_short = short_re.fullmatch(stem)
        if m_full:
            code, seq, title = m_full.groups()
            mode = "full"
        elif m_short:
            code, seq, title = m_short.groups()
            mode = "short"
        else:
            errors.append(f"文件名不符合编号规范（{date}-NNN-标题 或 {short_day}NNN-标题）：{stem}")
            continue
        pairs.append({
            "stem": stem,
            "code": code,
            "seq": seq,
            "title": title,
            "mode": mode,
            "mp4": mp4s[stem],
            "txt": txts[stem],
        })

    if not pairs and not errors:
        errors.append(f"03-成片 内没有任何成片与简介：{delivery}")
    return pairs, errors


def check_batch(batch_dir: Path, brand: str = "auto"):
    batch_dir = batch_dir.resolve(strict=True)
    date = parse_batch_date(batch_dir)
    resolved_brand = detect_brand(batch_dir, brand)
    delivery = batch_dir / "03-成片"

    pairs, errors = collect_flat_pairs(delivery, date)
    seen_titles = {}
    seen_bodies = {}

    for item in pairs:
        stem = item["stem"]
        code = item["code"]
        title = item["title"]

        if len(stem) > 30:
            errors.append(f"主文件名超过 30 字符（{len(stem)}）：{stem}")

        nt = normalize_text(title)
        if not nt:
            errors.append(f"标题为空：{stem}")
        elif nt in seen_titles:
            errors.append(f"标题雷同：{stem} 与 {seen_titles[nt]}")
        else:
            seen_titles[nt] = stem

        try:
            raw_txt = item["txt"].read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"简介不是有效 UTF-8 编码：{item['txt'].name}")
            continue

        prefix = code + " "
        if not raw_txt.startswith(prefix):
            errors.append(f"简介首行未以 {prefix!r} 开头：{item['txt'].name}")

        tags = TAG_PATTERN.findall(raw_txt)
        if len(tags) != 5:
            errors.append(f"话题数量不是 5 个（当前 {len(tags)} 个）：{item['txt'].name}")
        elif len(set(tags)) != 5:
            errors.append(f"存在重复话题：{item['txt'].name} -> {tags}")

        # Body without code prefix and tags
        body = TAG_PATTERN.sub("", raw_txt[len(prefix):] if raw_txt.startswith(prefix) else raw_txt).strip()
        nb = normalize_text(body)
        if not nb:
            errors.append(f"简介正文为空：{item['txt'].name}")
        elif nb in seen_bodies:
            errors.append(f"简介正文雷同：{item['txt'].name} 与 {seen_bodies[nb]}")
        else:
            seen_bodies[nb] = item["txt"].name

        combined = title + "\n" + raw_txt
        for w in TOURISM_FORBIDDEN:
            if w in combined:
                errors.append(f"包含旅游禁词 {w!r}：{stem}")
        for w in CTA_FORBIDDEN:
            if w in body:
                errors.append(f"简介包含行动引导词 {w!r}：{item['txt'].name}")
        if PRICE_PATTERN.search(body) or any(w in body for w in PRICE_WORDS):
            errors.append(f"简介正文包含价格表述：{item['txt'].name}")

        if resolved_brand == "斯拉普":
            if PRICE_PATTERN.search(title) or any(w in title for w in PRICE_WORDS):
                errors.append(f"斯拉普标题包含价格表述：{stem}")
            for w in SILAPU_PACKAGE_FORBIDDEN:
                if w in combined:
                    errors.append(f"斯拉普口径禁用套餐权益词 {w!r}：{stem}")
            if "斯拉普" not in body:
                errors.append(f"斯拉普简介未包含「斯拉普」：{item['txt'].name}")
            if "鲅鱼圈" not in body:
                errors.append(f"斯拉普简介未自然带出「鲅鱼圈」：{item['txt'].name}")
            byq_tags = [t for t in tags if "鲅鱼圈" in t]
            if len(byq_tags) != 1:
                errors.append(f"斯拉普话题需恰好含 1 个「鲅鱼圈」相关标签（当前 {len(byq_tags)}）：{item['txt'].name}")

    return {
        "batch": str(batch_dir),
        "date": date,
        "brand": resolved_brand,
        "count": len(pairs),
        "modes": sorted({p["mode"] for p in pairs}),
        "errors": errors,
        "pairs": pairs,
    }


def convert_to_short(batch_dir: Path, brand: str = "auto", dry_run: bool = False):
    result = check_batch(batch_dir, brand=brand)
    if result["errors"]:
        raise ValueError("发布校验未通过，已停止改短号：\n- " + "\n- ".join(result["errors"][:20]))

    date = result["date"]
    short_day = date[-2:]
    delivery = Path(result["batch"]) / "03-成片"
    records = Path(result["batch"]) / "工程"
    manifest = records / "发布短号映射.json"

    mapping = []
    plan = []
    used_short = set()
    for item in result["pairs"]:
        short_code = short_day + item["seq"]
        if short_code in used_short:
            raise ValueError(f"短号重复：{short_code}")
        used_short.add(short_code)
        new_stem = f"{short_code}-{item['title']}"
        if len(new_stem) > 30:
            raise ValueError(f"短号主文件名超过 30 字符（{len(new_stem)}）：{new_stem}")

        prod_code = f"{date}-{item['seq']}"
        new_mp4 = delivery / f"{new_stem}.mp4"
        new_txt = delivery / f"{new_stem}.txt"
        old_text = item["txt"].read_bytes().decode("utf-8")
        new_text = short_code + old_text[len(item["code"]):] if item["mode"] == "full" else old_text

        plan.append((item, new_mp4, new_txt, new_text))
        mapping.append({
            "production_number": prod_code,
            "publication_number": short_code,
            "production_file": f"03-成片/{prod_code}-{item['title']}.mp4",
            "publication_file": f"03-成片/{new_stem}.mp4",
        })

    if not dry_run:
        for item, new_mp4, new_txt, new_text in plan:
            if item["mp4"] != new_mp4:
                if new_mp4.exists():
                    raise ValueError(f"目标文件已存在：{new_mp4}")
                item["mp4"].rename(new_mp4)
            if item["txt"] != new_txt:
                if new_txt.exists():
                    raise ValueError(f"目标文件已存在：{new_txt}")
                item["txt"].unlink()
            new_txt.write_text(new_text, encoding="utf-8", newline="\n")
        save(manifest, mapping)

    return len(plan), manifest


def main():
    parser = argparse.ArgumentParser(description="小V猫发布包校验、平铺与原地短号工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="校验 03-成片 的小V猫发布合规性")
    p_check.add_argument("batch", type=Path, help="批次目录（含 03-成片）")
    p_check.add_argument("--brand", choices=("auto", "斯拉普", "龙门汤", "generic"), default="auto")

    p_flat = sub.add_parser("flatten", help="将旧批次 03-成片 的子目录平铺到根目录")
    p_flat.add_argument("batch", type=Path, help="批次目录（含 03-成片）")
    p_flat.add_argument("--dry-run", action="store_true")

    p_short = sub.add_parser("to-short", help="校验通过后在 03-成片 原地改为短号（不新建 04-发布）")
    p_short.add_argument("batch", type=Path, help="批次目录（含 03-成片）")
    p_short.add_argument("--brand", choices=("auto", "斯拉普", "龙门汤", "generic"), default="auto")
    p_short.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()
    try:
        if args.cmd == "flatten":
            moved = flatten_delivery(args.batch.resolve(strict=True), dry_run=args.dry_run)
            print(f"{'[DRY-RUN] ' if args.dry_run else ''}已平铺 {moved} 个文件到 03-成片 根目录")
        elif args.cmd == "check":
            res = check_batch(args.batch, brand=args.brand)
            print(f"批次：{res['batch']} | 口径：{res['brand']} | 成片对数：{res['count']} | 编号模式：{res['modes']}")
            if res["errors"]:
                print(f"发现 {len(res['errors'])} 项问题：")
                for err in res["errors"]:
                    print(" -", err)
                sys.exit(1)
            print("校验全部通过（0 项问题）")
        elif args.cmd == "to-short":
            count, manifest = convert_to_short(args.batch, brand=args.brand, dry_run=args.dry_run)
            print(f"{'[DRY-RUN] ' if args.dry_run else ''}已完成 {count} 条原地短号转换，映射记录：{manifest}")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
