"""Đặt đủ ảnh `_synthetic.jpg` của lớp C vào thư mục bản xuất, từ thư mục teammate gửi lại.

Cách chạy (từ services/ai, để có Pillow):
    uv run python ..\\..\\eval\\tools\\fill_lop_c.py ..\\..\\eval\\data\\lop-c-tra-ve ..\\..\\eval\\data\\a6-0312

Đối số 1: thư mục teammate gửi lại (chứa mapping.json ở đâu đó bên trong, thường là lop-C/mapping.json).
Đối số 2: thư mục bản xuất (có cases.jsonl và frames/).

Với mỗi khung hình lớp C (theo mapping.json), file đích là frames/.../<tên>_synthetic.jpg, lấy theo thứ tự:
  1. ảnh teammate đã sửa đúng tên đó (<tên>_synthetic.jpg / .jpeg / .png);
  2. nếu không có: ảnh đã sửa của khung khác cùng nhóm bX-aY (cùng một lần chụp, 3 khung gần như giống nhau);
  3. nếu không có: chính ảnh gốc (khung không sửa).
Ghi nhật ký vào eval/results/a6-0312/lop-c-sua-anh.csv (chỉ tên ca, tên file và nguồn; không có ảnh hay lời khiếu nại).
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

EXTS = (".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG", ".webp")


def find_mapping(root: Path) -> Path:
    hits = sorted(root.rglob("mapping.json"))
    if not hits:
        sys.exit(f"Không thấy mapping.json trong {root}")
    return hits[0]


def edited_for(folder: Path, stem: str) -> Path | None:
    for ext in EXTS:
        p = folder / f"{stem}_synthetic{ext}"
        if p.is_file():
            return p
    return None


def write_jpeg(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in (".jpg", ".jpeg"):
        shutil.copyfile(src, dst)
        return
    try:
        from PIL import Image
    except ImportError:
        sys.exit(f"{src.name} không phải JPEG và máy chưa có Pillow: chạy lệnh từ services/ai bằng 'uv run python ...'")
    with Image.open(src) as im:
        im.convert("RGB").save(dst, "JPEG", quality=92)


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    returned, export = Path(sys.argv[1]), Path(sys.argv[2])
    mapping_path = find_mapping(returned)
    base = mapping_path.parent
    mapping: dict[str, str] = json.loads(mapping_path.read_text(encoding="utf-8"))

    # group key = (case folder, tier folder, "bX-aY")
    groups: dict[tuple[str, str], list[str]] = {}
    for rel in mapping:
        case_dir, tier, name = rel.split("/")
        prefix = "-".join(Path(name).stem.split("-")[:2])
        groups.setdefault((case_dir, prefix), []).append(rel)

    log, counts = [], Counter()
    for rel, key in sorted(mapping.items()):
        case_dir, tier, name = rel.split("/")
        stem = Path(name).stem
        folder = base / case_dir / tier
        dst = export / (key[: -len(".jpg")] + "_synthetic.jpg")
        src = edited_for(folder, stem)
        source = "da_sua"
        if src is None:
            prefix = "-".join(stem.split("-")[:2])
            for other in sorted(groups[(case_dir, prefix)]):
                o_case, o_tier, o_name = other.split("/")
                cand = edited_for(base / o_case / o_tier, Path(o_name).stem)
                if cand is not None:
                    src, source = cand, "chep_anh_sua_cung_nhom"
                    break
        if src is None:
            src, source = export / key, "anh_goc"
            if not src.is_file():
                src, source = folder / name, "anh_goc"
        write_jpeg(src, dst)
        counts[(case_dir.split("_")[0], source)] += 1
        log.append({"ca": case_dir.split("_")[0], "khung": name, "nguon": source})

    results = export.parent.parent / "results" / export.name
    results.mkdir(parents=True, exist_ok=True)
    with (results / "lop-c-sua-anh.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["ca", "khung", "nguon"])
        w.writeheader()
        w.writerows(log)
    print(f"Đã đặt {len(log)} file _synthetic.jpg vào {export / 'frames'}")
    for case in sorted({c for c, _ in counts}):
        parts = ", ".join(f"{s} {counts[(case, s)]}" for s in ("da_sua", "chep_anh_sua_cung_nhom", "anh_goc") if counts[(case, s)])
        print(f"  {case}: {parts}")
    print(f"Nhật ký: {results / 'lop-c-sua-anh.csv'}")


if __name__ == "__main__":
    main()
