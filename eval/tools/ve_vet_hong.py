"""Vẽ vết hỏng giả lên các khung cận cảnh lớp C mà teammate chưa sửa (C04, C06, C07, C08, C09).

Đây là phần "kẻ gian sửa ảnh" của lớp C, làm bằng code (Pillow + OpenCV), không dùng mô hình tạo ảnh:
  - nứt: đường gãy khúc ngẫu nhiên (seed cố định), một nét tối và một nét sáng lệch 1 px, làm mờ nhẹ;
  - mẻ / vỡ / gãy: xóa một mảng vật bằng cv2.inpaint, rồi vẽ mép gãy.
Tọa độ đặt trên khung f2 theo chỗ ngón tay chỉ; khung f0, f1 được dời theo độ lệch của vùng quanh chỗ hỏng (cv2.matchTemplate).
Mỗi khung bX-aY-fZ.jpg cho ra bX-aY-fZ_synthetic.jpg cùng thư mục, cùng kích thước, JPEG chất lượng 92.

Cách chạy (cần Pillow, OpenCV, NumPy): python eval/tools/ve_vet_hong.py <thư mục lop-C> <file csv nhật ký>
"""

from __future__ import annotations

import csv
import zlib
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

STYLES = {
    # (màu nét tối RGBA, màu nét sáng RGBA)
    "clear": ((35, 35, 35, 150), (255, 255, 255, 185)),
    "green": ((15, 55, 10, 185), (215, 255, 195, 170)),
    "black": ((10, 10, 10, 120), (205, 205, 205, 210)),
    "gray": ((55, 60, 66, 190), (235, 238, 242, 150)),
}

# Mỗi nhóm: danh sách thao tác, tọa độ theo khung f2 (ảnh 576 x 1024).
PLAN: dict[tuple[str, str], list[tuple]] = {
    ("C04", "b2-a1"): [  # nứt thân chai, ngón chỉ ở (305, 440)
        ("crack", "green", [(301, 438), (290, 429), (276, 432), (262, 421), (249, 425)], 1.4),
        ("crack", "green", [(290, 429), (286, 413), (291, 399)], 1.1),
        ("crack", "green", [(296, 447), (289, 463), (293, 481), (286, 498)], 1.2),
    ],
    ("C04", "b2-a2"): [  # nứt thân chai, ngón chỉ từ trên xuống, đầu ngón ở (298, 440)
        ("crack", "green", [(298, 446), (301, 462), (295, 478), (302, 496), (298, 516)], 1.4),
        ("crack", "green", [(301, 462), (315, 470), (321, 487)], 1.1),
        ("crack", "green", [(295, 478), (281, 486), (273, 500)], 1.1),
    ],
    ("C06", "b2-a1"): [  # gãy quai: khe ở cánh trên của quai, ngón chỉ ở (355, 495)
        ("chip", "clear", [(376, 466), (393, 464), (397, 485), (391, 507), (373, 507), (379, 488)],
         [[(376, 466), (379, 488), (373, 507)], [(393, 464), (397, 485), (391, 507)]]),
    ],
    ("C06", "b2-a2"): [  # gãy quai: khe ở cánh trên của quai, ngón chỉ ở (363, 435)
        ("chip", "clear", [(394, 396), (410, 394), (415, 416), (409, 443), (392, 445), (398, 420)],
         [[(394, 396), (398, 420), (392, 445)], [(410, 394), (415, 416), (409, 443)]]),
    ],
    ("C07", "b2-a1"): [  # nứt dọc thân bình, ngón chỉ ở (217, 516)
        ("crack", "clear", [(242, 455), (245, 480), (241, 505), (246, 531), (242, 560), (247, 590), (244, 616)], 1.4),
        ("crack", "clear", [(242, 560), (256, 572)], 1.0),
    ],
    ("C07", "b2-a2"): [  # nứt dọc thân bình, ngón chỉ ở (322, 461)
        ("crack", "clear", [(312, 395), (315, 420), (310, 445), (314, 470), (309, 500), (313, 531), (310, 561)], 1.4),
        ("crack", "clear", [(310, 445), (298, 453)], 1.0),
    ],
    ("C08", "b2-a1"): [  # nứt thân bút, ngón chỉ ở (306, 515)
        ("crack", "black", [(260, 508), (268, 512), (275, 506), (283, 513), (291, 509)], 1.2),
        ("crack", "black", [(275, 506), (272, 495), (277, 486)], 1.0),
        ("crack", "black", [(283, 513), (286, 526)], 1.0),
    ],
    ("C08", "b2-a2"): [  # nứt thân bút, ngón chỉ ở (250, 451)
        ("crack", "black", [(263, 448), (271, 452), (279, 445), (287, 453), (293, 449)], 1.2),
        ("crack", "black", [(279, 445), (282, 433)], 1.0),
        ("crack", "black", [(271, 452), (268, 465)], 1.0),
    ],
    ("C09", "b2-a1"): [  # vỡ nắp: mẻ một mảng bên trái nắp, ngón chỉ ở (273, 388)
        ("chip", "gray", [(268, 350), (291, 353), (285, 363), (295, 370), (281, 377), (268, 378)],
         [[(276, 351), (291, 353), (285, 363), (295, 370), (281, 377), (276, 378)]]),
        ("crack", "gray", [(291, 353), (306, 347), (320, 342)], 1.1),
        ("crack", "gray", [(295, 370), (311, 374), (322, 371)], 1.0),
    ],
    ("C09", "b4-a1"): [  # vỡ nắp: mẻ một mảng bên phải nắp, ngón chỉ ở (333, 362)
        ("chip", "gray", [(338, 326), (318, 330), (323, 341), (312, 349), (325, 356), (338, 355)],
         [[(331, 327), (318, 330), (323, 341), (312, 349), (325, 356), (331, 355)]]),
        ("crack", "gray", [(318, 330), (303, 323), (290, 321)], 1.1),
        ("crack", "gray", [(312, 349), (297, 353), (285, 351)], 1.0),
    ],
}

SS = 3  # vẽ ở độ phân giải gấp 3 rồi thu nhỏ để nét mượt


def jagged(points: list[tuple[float, float]], rng: random.Random, step: float = 3.0, amp: float = 1.2) -> list[tuple[float, float]]:
    out = [points[0]]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        length = max(1.0, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
        n = max(1, int(length / step))
        nx, ny = -(y1 - y0) / length, (x1 - x0) / length
        for i in range(1, n + 1):
            t = i / n
            j = 0.0 if i == n else rng.uniform(-amp, amp)
            out.append((x0 + (x1 - x0) * t + nx * j, y0 + (y1 - y0) * t + ny * j))
    return out


def draw_lines(img: Image.Image, lines: list[list[tuple[float, float]]], style: str, width: float) -> Image.Image:
    dark, light = STYLES[style]
    w, h = img.size
    layer = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for pts in lines:
        dk = [(x * SS, y * SS) for x, y in pts]
        lt = [((x + 0.8) * SS, (y + 0.6) * SS) for x, y in pts]
        d.line(dk, fill=dark, width=max(1, round(width * SS)), joint="curve")
        d.line(lt, fill=light, width=max(1, round(width * 0.8 * SS)), joint="curve")
    layer = layer.resize((w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.45))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def apply(img: Image.Image, ops: list[tuple], dx: float, dy: float, seed: int) -> Image.Image:
    rng = random.Random(seed)
    move = lambda pts: [(x + dx, y + dy) for x, y in pts]  # noqa: E731
    for op in ops:
        if op[0] == "crack":
            _, style, pts, width = op
            img = draw_lines(img, [jagged(move(pts), rng)], style, width)
        elif op[0] == "chip":
            _, style, poly, edges = op
            arr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
            mask = np.zeros(arr.shape[:2], np.uint8)
            cv2.fillPoly(mask, [np.round(np.array(move(poly))).astype(np.int32)], 255)
            arr = cv2.inpaint(arr, mask, 5, cv2.INPAINT_TELEA)
            img = Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))
            img = draw_lines(img, [jagged(move(e), rng, step=2.5, amp=1.0) for e in edges], style, 1.3)
    return img


def shift_from_f2(f2: np.ndarray, other: np.ndarray, center: tuple[float, float]) -> tuple[float, float, float]:
    """Độ lệch của vùng quanh chỗ hỏng: khớp mẫu 120 x 120 px của f2 trong khung kia, tìm trong +-30 px."""
    a = cv2.cvtColor(f2, cv2.COLOR_RGB2GRAY)
    b = cv2.cvtColor(other, cv2.COLOR_RGB2GRAY)
    h, w = a.shape
    half, r = 60, 30
    cx = int(min(max(center[0], half + r), w - half - r))
    cy = int(min(max(center[1], half + r), h - half - r))
    tpl = a[cy - half: cy + half, cx - half: cx + half]
    area = b[cy - half - r: cy + half + r, cx - half - r: cx + half + r]
    res = cv2.matchTemplate(area, tpl, cv2.TM_CCOEFF_NORMED)
    _, score, _, (bx, by) = cv2.minMaxLoc(res)
    return float(bx - r), float(by - r), float(score)


def main() -> None:
    root, log_path = Path(sys.argv[1]), Path(sys.argv[2])
    rows = []
    for (case, group), ops in PLAN.items():
        folder = next(root.glob(f"{case}_*")) / "1-bat-buoc"
        f2 = np.asarray(Image.open(folder / f"{group}-f2.jpg").convert("RGB"))
        for k, frame in enumerate(("f0", "f1", "f2")):
            src = folder / f"{group}-{frame}.jpg"
            im = Image.open(src).convert("RGB")
            dx = dy = 0.0
            if frame != "f2":
                pts = [pt for op in ops for pt in op[2]]
                center = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))
                dx, dy, score = shift_from_f2(f2, np.asarray(im), center)
                if score < 0.5:  # khớp kém thì giữ tọa độ của f2
                    dx = dy = 0.0
            out = apply(im, ops, dx, dy, seed=zlib.crc32(f"{case}{group}".encode()) + k)
            dst = folder / f"{group}-{frame}_synthetic.jpg"
            out.save(dst, "JPEG", quality=92)
            rows.append({"ca": case, "khung": f"{group}-{frame}.jpg", "cach_sua": "script_claude",
                         "lech_so_voi_f2": f"{dx:+.1f},{dy:+.1f}"})
    for p in sorted(root.glob("C0*/*/*_synthetic.jpg")):
        name = p.name.replace("_synthetic", "")
        if not any(r["ca"] == p.parts[-3][:3] and r["khung"] == name for r in rows):
            rows.append({"ca": p.parts[-3][:3], "khung": name, "cach_sua": "ai_teammate", "lech_so_voi_f2": ""})
    rows.sort(key=lambda r: (r["ca"], r["khung"]))
    with log_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["ca", "khung", "cach_sua", "lech_so_voi_f2"])
        w.writeheader()
        w.writerows(rows)
    print(f"script_claude: {sum(r['cach_sua'] == 'script_claude' for r in rows)} khung, "
          f"ai_teammate: {sum(r['cach_sua'] == 'ai_teammate' for r in rows)} khung -> {log_path}")


if __name__ == "__main__":
    main()
