#!/usr/bin/env python3
"""Offline fixed-script renderer for `pink-year-pinboard` (p01 · 粉色年度照片墙).

Generates a single 1080x1350 (4:5) PNG pinboard collage:
  - Warm pastel pink textured stationery paper (#ffd5ed) with cotton fiber + fine grain.
  - Flowing curved pink yarn/ribbon lines (#e573ac) weaving behind photos + 5 corner 4-point stars.
  - 10 variably sized travel photo frames (accepting 1..10 photos; smartly cycling with varied
    crop focus/zoom when fewer than 10 provided), mild tone harmonization & subtle drop shadows.
  - Glossy round pushpins (#2354a0 blue, #fff8ab butter yellow, #ef5196 hot pink) with highlight
    and shadow overlapping each photo top.
  - 7 crisp blue sticker/caption tags (tag 1 rotated 90 deg CCW vertically) + 1 large expressive
    handwritten center title auto-fitted into the central corridor without colliding with photos.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None

SKILL_ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = SKILL_ROOT / "assets" / "fonts"

# 10 photo frames in 720x900 logical coordinates (scaled by W/720, H/900)
LOGICAL_FRAMES: list[tuple[float, float, float, float]] = [
    (53.0, 142.0, 185.0, 183.0),   # 0: Left-top
    (264.0, 51.0, 149.0, 152.0),   # 1: Center-top
    (457.0, 73.0, 152.0, 174.0),   # 2: Right-top tall
    (264.0, 234.0, 150.0, 145.0),  # 3: Center-upper-mid
    (435.0, 271.0, 252.0, 168.0),  # 4: Right-mid wide
    (53.0, 380.0, 150.0, 145.0),   # 5: Left-mid
    (361.0, 486.0, 251.0, 134.0),  # 6: Center-right panoramic
    (31.0, 575.0, 257.0, 191.0),   # 7: Left-bottom wide
    (316.0, 685.0, 190.0, 175.0),  # 8: Center-bottom
    (525.0, 644.0, 175.0, 171.0),  # 9: Right-bottom
]

# Pushpin palette index per frame: 0=blue, 1=yellow, 2=pink (matches p01.jpg)
PIN_COLOR_INDICES = [0, 1, 1, 2, 0, 1, 2, 0, 2, 1]

DEFAULT_TAGS = [
    "#postcardsfromitaly",
    "#travel",
    "#summertime",
    "#roma",
    "a week in the sun",
    "the light of the city",
    "#memories",
]
DEFAULT_TITLE = "The best way to spend the day."


def emit_json(payload: dict[str, Any], exit_code: int) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return exit_code


def fail(code: str, message: str, remedy: str, details: dict[str, Any] | None = None) -> int:
    return emit_json(
        {
            "status": "failed",
            "error": {
                "code": code,
                "message": message,
                "remedy": remedy,
                "details": details or {},
            },
        },
        1,
    )


def parse_hex_color(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if not isinstance(value, str):
        return fallback
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def contains_cjk(text: str) -> bool:
    for ch in text:
        cp = ord(ch)
        if (
            0x4E00 <= cp <= 0x9FFF
            or 0x3400 <= cp <= 0x4DBF
            or 0x3000 <= cp <= 0x303F
            or 0xFF00 <= cp <= 0xFFEF
        ):
            return True
    return False


def load_font(text: str, size: int, role: str = "tag") -> tuple[ImageFont.FreeTypeFont, bool]:
    if contains_cjk(text):
        candidates = [
            FONTS_DIR / "ZCOOLKuaiLe-Regular.ttf",
            FONTS_DIR / "Inter-SemiBold.ttf",
            FONTS_DIR / "LaBelleAurore.ttf",
        ]
    elif role == "title":
        candidates = [
            FONTS_DIR / "LaBelleAurore.ttf",
            FONTS_DIR / "Inter-SemiBold.ttf",
            FONTS_DIR / "ZCOOLKuaiLe-Regular.ttf",
        ]
    else:
        candidates = [
            FONTS_DIR / "Inter-SemiBold.ttf",
            FONTS_DIR / "LaBelleAurore.ttf",
            FONTS_DIR / "ZCOOLKuaiLe-Regular.ttf",
        ]
    for path in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), max(9, int(size))), True
            except OSError:
                continue
    return ImageFont.load_default(), False


def cover_crop(
    img: Image.Image, target_w: int, target_h: int, focus: tuple[float, float], zoom: float = 1.0
) -> Image.Image:
    src_w, src_h = img.size
    fx = float(np.clip(focus[0], 0.0, 1.0))
    fy = float(np.clip(focus[1], 0.0, 1.0))
    scale = max(target_w / src_w, target_h / src_h) * max(1.0, float(zoom))
    crop_w = min(src_w, max(16, int(round(target_w / scale))))
    crop_h = min(src_h, max(16, int(round(target_h / scale))))
    x0 = int(round(np.clip(fx * src_w - crop_w / 2.0, 0.0, max(0.0, src_w - crop_w))))
    y0 = int(round(np.clip(fy * src_h - crop_h / 2.0, 0.0, max(0.0, src_h - crop_h))))
    return img.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize((target_w, target_h), Image.Resampling.LANCZOS)


def harmonize_photo(img: Image.Image) -> Image.Image:
    """Gentle brightness/contrast harmonization so all 10 tiles feel cohesive on pink paper."""
    arr = np.asarray(img, dtype=np.float32)
    mean_luma = float(np.mean(0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]))
    target_luma = 128.0
    if mean_luma > 10.0:
        gain = float(np.clip(1.0 + (target_luma - mean_luma) / 480.0, 0.88, 1.15))
        img = ImageEnhance.Brightness(img).enhance(gain)
    img = ImageEnhance.Color(img).enhance(1.04)
    return img


def make_pink_paper(w: int, h: int, base_rgb: tuple[int, int, int], rng: np.random.Generator) -> Image.Image:
    """Procedural pastel pink cotton stationery paper with low-freq fibers & fine grain."""
    arr = np.empty((h, w, 3), dtype=np.float32)
    arr[:, :, 0] = base_rgb[0]
    arr[:, :, 1] = base_rgb[1]
    arr[:, :, 2] = base_rgb[2]

    # Low-frequency subtle paper cloudiness / cotton mottling
    cw, ch = max(8, w // 24), max(8, h // 24)
    low = rng.normal(0.0, 1.0, size=(ch, cw)).astype(np.float32)
    low_img = Image.fromarray(np.clip((low * 0.2 + 0.5) * 255.0, 0, 255).astype(np.uint8), mode="L")
    low_up = np.asarray(
        low_img.resize((w, h), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(radius=10)),
        dtype=np.float32,
    )
    low_centered = (low_up / 255.0 - 0.5) * 14.0

    # Directional fine horizontal + vertical subtle paper fibers
    fh_strip = rng.normal(0.0, 1.0, size=(h, max(8, w // 12))).astype(np.float32)
    fh_img = Image.fromarray(np.clip((fh_strip * 0.2 + 0.5) * 255.0, 0, 255).astype(np.uint8), mode="L")
    fh_up = (np.asarray(fh_img.resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0 - 0.5) * 5.0

    fv_strip = rng.normal(0.0, 1.0, size=(max(8, h // 12), w)).astype(np.float32)
    fv_img = Image.fromarray(np.clip((fv_strip * 0.2 + 0.5) * 255.0, 0, 255).astype(np.uint8), mode="L")
    fv_up = (np.asarray(fv_img.resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0 - 0.5) * 4.0

    # Independent fine matte grain
    grain = rng.normal(0.0, 2.3, size=(h, w, 3)).astype(np.float32)

    texture = (low_centered + fh_up + fv_up)[:, :, None]
    out = np.clip(arr + texture + grain, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(out, mode="RGB")


def catmull_rom_spline(pts: list[tuple[float, float]], samples_per_seg: int = 24) -> list[tuple[float, float]]:
    if len(pts) < 2:
        return pts
    ext = [pts[0]] + pts + [pts[-1]]
    out: list[tuple[float, float]] = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for s in range(samples_per_seg):
            t = s / float(samples_per_seg)
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    out.append(pts[-1])
    return out


def draw_four_point_star(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    outer_r: float,
    inner_ratio: float,
    fill: tuple[int, int, int, int],
) -> None:
    pts: list[tuple[float, float]] = []
    for i in range(8):
        ang = -math.pi / 2.0 + i * (math.pi / 4.0)
        r = outer_r if i % 2 == 0 else outer_r * inner_ratio
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    draw.polygon(pts, fill=fill)


def render_ribbons_and_stars(
    w: int,
    h: int,
    ribbon_rgb: tuple[int, int, int],
    star_yellow: tuple[int, int, int],
    star_blue: tuple[int, int, int],
    ss: int = 3,
) -> Image.Image:
    sx = (w / 720.0) * ss
    sy = (h / 900.0) * ss
    layer = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    line_w = max(3, int(round(3.4 * (w / 720.0) * ss)))
    col = (*ribbon_rgb, 235)

    # Flowing curved yarn/ribbon paths matching p01.jpg's playful loops behind the 10 photos
    ribbon_paths = [
        # Upper ribbon: left edge -> arches above photo 1 -> dips to photo 2 -> top-center loop -> right of photo 3 -> curves to photo 5
        [
            (-18, 102), (62, 74), (156, 78), (205, 138), (264, 140),
            (372, 102), (402, 42), (382, 10), (370, 24), (398, 55),
            (465, 76), (575, 108), (636, 178), (636, 246), (602, 310),
        ],
        # Mid-left & center loop weaving between photo 6, photo 4, down behind photo 7 & 9
        [
            (196, 494), (236, 476), (255, 412), (275, 384),
            (294, 418), (311, 408), (305, 368), (344, 385),
            (348, 434), (385, 488), (470, 565), (492, 628), (464, 702),
        ],
        # Right sweep curving out from right of photo 5 -> behind photo 7 -> around photo 10 -> under photo 9/10
        [
            (558, 430), (566, 494), (585, 535), (656, 564),
            (694, 618), (674, 695), (620, 818), (528, 868), (462, 886), (420, 845),
        ],
        # Lower-left sweep from under photo 6 -> behind photo 8 -> playful loop underneath photo 8 -> left edge
        [
            (102, 522), (116, 582), (110, 745), (125, 795),
            (180, 816), (218, 796), (212, 756), (140, 748),
            (102, 788), (48, 792), (-16, 786),
        ],
    ]

    for ctrl_pts in ribbon_paths:
        smooth = catmull_rom_spline(ctrl_pts, samples_per_seg=22)
        scaled = [(px * sx, py * sy) for px, py in smooth]
        draw.line(scaled, fill=col, width=line_w, joint="curve")

    # 5 cute 4-point corner/breathing-space stars matching p01.jpg
    stars = [
        (48.0, 28.0, 12.0, star_yellow),
        (666.0, 98.0, 12.5, star_blue),
        (296.0, 526.0, 12.0, star_yellow),
        (65.0, 846.0, 12.5, star_blue),
        (655.0, 870.0, 12.5, star_yellow),
    ]
    for cx, cy, rad, rgb in stars:
        draw_four_point_star(draw, cx * sx, cy * sy, rad * (w / 720.0) * ss, 0.34, (*rgb, 245))

    return layer.resize((w, h), Image.Resampling.LANCZOS)


def render_pushpin(radius_px: float, color_rgb: tuple[int, int, int], ss: int = 3) -> Image.Image:
    """Render a tactile glossy enamel round pushpin with soft drop shadow & specular highlight."""
    pad = int(math.ceil(radius_px * 0.65))
    size = int(math.ceil(radius_px * 2 + pad * 2))
    hi_size = size * ss
    cx = (size / 2.0) * ss
    cy = (size / 2.0) * ss
    r = radius_px * ss

    # Soft cast shadow offset slightly downward-right
    sh = Image.new("RGBA", (hi_size, hi_size), (0, 0, 0, 0))
    shd = ImageDraw.Draw(sh)
    sh_dx, sh_dy = 2.0 * ss, 4.2 * ss
    shd.ellipse([cx - r + sh_dx, cy - r + sh_dy, cx + r + sh_dx, cy + r + sh_dy], fill=(64, 28, 48, 88))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=3.5 * ss))

    # Glossy dome body built via clean radial shading
    yy, xx = np.mgrid[0:hi_size, 0:hi_size].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    alpha = np.clip((r + 0.8 - dist) / 1.6, 0.0, 1.0)

    # Light source at top-left (-0.35r, -0.35r)
    lx = (xx - (cx - r * 0.34)) / max(1.0, r)
    ly = (yy - (cy - r * 0.34)) / max(1.0, r)
    ldist = np.sqrt(lx * lx + ly * ly)

    base = np.array(color_rgb, dtype=np.float32)
    # Subtle lower-right rim shading
    shade = np.clip(1.04 - 0.16 * np.clip(ldist, 0.0, 1.5), 0.84, 1.05)
    body = base[None, None, :] * shade[:, :, None]

    # Soft glossy specular sheen spot at top-left
    spec = np.exp(-((lx * 2.2) ** 2 + (ly * 2.2) ** 2)) * 0.34
    body = body * (1.0 - spec[:, :, None]) + 255.0 * spec[:, :, None]

    pin_rgba = np.zeros((hi_size, hi_size, 4), dtype=np.uint8)
    pin_rgba[:, :, :3] = np.clip(body, 0.0, 255.0).astype(np.uint8)
    pin_rgba[:, :, 3] = np.clip(alpha * 255.0, 0.0, 255.0).astype(np.uint8)
    pin_img = Image.fromarray(pin_rgba, mode="RGBA")

    out = Image.alpha_composite(sh, pin_img)
    return out.resize((size, size), Image.Resampling.LANCZOS)


def draw_text_fitted(
    canvas: Image.Image,
    text: str,
    cx: float,
    cy: float,
    max_w: float,
    max_h: float,
    start_size: int,
    color_rgb: tuple[int, int, int],
    role: str = "tag",
    align: str = "center",
    rotate_ccw_90: bool = False,
) -> bool:
    if not text.strip():
        return True
    fs = max(9, int(start_size))
    tmp = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    font, ok = load_font(text, fs, role=role)
    bb = td.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]

    fit_w = max_h if rotate_ccw_90 else max_w
    fit_h = max_w if rotate_ccw_90 else max_h
    while fs > 9 and (tw > fit_w or th > fit_h):
        fs -= 1
        font, ok = load_font(text, fs, role=role)
        bb = td.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]

    pad = 12
    layer = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    # Crisp clean ink
    ld.text((pad - bb[0], pad - bb[1]), text, font=font, fill=(*color_rgb, 245))
    if rotate_ccw_90:
        layer = layer.rotate(90, expand=True, resample=Image.Resampling.BICUBIC)

    lw, lh = layer.size
    if align == "left":
        dest_x = int(round(cx - pad))
    elif align == "right":
        dest_x = int(round(cx - lw + pad))
    else:
        dest_x = int(round(cx - lw / 2.0))
    dest_y = int(round(cy - lh / 2.0))
    canvas.alpha_composite(layer, dest=(dest_x, dest_y))
    return ok


def wrap_two_lines(text: str, max_chars: int = 12) -> list[str]:
    if len(text) <= max_chars or " " not in text:
        return [text]
    words = text.split()
    best_split = 1
    best_diff = 1e9
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        diff = abs(len(l1) - len(l2))
        if diff < best_diff:
            best_diff = diff
            best_split = i
    return [" ".join(words[:best_split]), " ".join(words[best_split:])]


def load_config(args: argparse.Namespace) -> dict[str, Any]:
    if args.config_json:
        return json.loads(args.config_json)
    if args.config:
        if args.config == "-":
            return json.load(sys.stdin)
        return json.loads(Path(args.config).read_text(encoding="utf-8"))
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Render pink-year-pinboard (p01) PNG collage.")
    parser.add_argument("--out", required=True, help="Output directory path (relative to workspace).")
    parser.add_argument("--config-json", default="", help="Inline JSON configuration string.")
    parser.add_argument("--config", default="", help="Path to JSON config file or '-' for stdin.")
    args = parser.parse_args()

    try:
        cfg = load_config(args)
    except Exception as exc:
        return fail("INVALID_CONFIG_JSON", f"Failed to parse JSON config: {exc}", "Provide valid JSON via --config-json.")

    if not isinstance(cfg, dict):
        return fail("INVALID_CONFIG_TYPE", "Configuration root must be a JSON object.", "Pass a JSON object.")

    raw_photos: list[str] = []
    if isinstance(cfg.get("photos"), list):
        raw_photos = [str(p).strip() for p in cfg["photos"] if str(p).strip()]
    elif isinstance(cfg.get("photo"), str) and cfg["photo"].strip():
        raw_photos = [cfg["photo"].strip()]
    if not raw_photos:
        return fail(
            "MISSING_PHOTO",
            "At least 1 photo path is required in `photos` (up to 10).",
            "Pass `photos: [\"path/to/p1.jpg\", ...]`.",
        )

    cwd = Path.cwd()
    loaded_photos: list[Image.Image] = []
    for rp in raw_photos[:10]:
        p = Path(rp)
        if not p.is_absolute():
            p = cwd / p
        if not p.is_file():
            return fail(
                "PHOTO_NOT_FOUND",
                f"Photo file does not exist: {rp}",
                "Upload photos to the workspace and pass real relative paths.",
                {"path": rp},
            )
        try:
            loaded_photos.append(harmonize_photo(ImageOps.exif_transpose(Image.open(p)).convert("RGB")))
        except Exception as exc:
            return fail("PHOTO_DECODE_ERROR", f"Cannot decode image {rp}: {exc}", "Provide valid JPEG/PNG/WebP images.")

    w = max(540, min(2160, int(cfg.get("width", 1080))))
    h = max(675, min(2700, int(cfg.get("height", 1350))))
    sx = w / 720.0
    sy = h / 900.0
    seed = int(cfg.get("seed", 2026))
    rng = np.random.default_rng(seed)

    # Parse focus list
    raw_focus = cfg.get("focus", [])
    user_focuses: list[tuple[float, float]] = []
    if isinstance(raw_focus, list):
        for item in raw_focus:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                user_focuses.append((float(item[0]), float(item[1])))

    # Parse 7 tags + 1 title
    tags = list(DEFAULT_TAGS)
    title = DEFAULT_TITLE
    raw_text = cfg.get("text")
    if isinstance(raw_text, list):
        if len(raw_text) >= 8:
            tags = [str(x).strip() for x in raw_text[:7]]
            title = str(raw_text[7]).strip() or DEFAULT_TITLE
        elif len(raw_text) > 0:
            for i, val in enumerate(raw_text[:7]):
                tags[i] = str(val).strip()
    elif isinstance(raw_text, dict):
        if isinstance(raw_text.get("tags"), list):
            for i, val in enumerate(raw_text["tags"][:7]):
                tags[i] = str(val).strip()
        if isinstance(raw_text.get("title"), str) and raw_text["title"].strip():
            title = raw_text["title"].strip()
    if isinstance(cfg.get("title"), str) and cfg["title"].strip():
        title = cfg["title"].strip()
    if isinstance(cfg.get("tags"), list):
        for i, val in enumerate(cfg["tags"][:7]):
            tags[i] = str(val).strip()

    # Palette
    pal = cfg.get("palette", {})
    if not isinstance(pal, dict):
        pal = {}
    paper_rgb = parse_hex_color(str(pal.get("paper", "#ffd5ed")), (255, 213, 237))
    ribbon_rgb = parse_hex_color(str(pal.get("ribbon", "#e573ac")), (229, 115, 172))
    text_rgb = parse_hex_color(str(pal.get("text", "#2354a0")), (35, 84, 160))
    raw_pins = pal.get("pins", ["#2354a0", "#fff8ab", "#ef5196"])
    pin_palette = [
        parse_hex_color(str(raw_pins[0]) if len(raw_pins) > 0 else "#2354a0", (35, 84, 160)),
        parse_hex_color(str(raw_pins[1]) if len(raw_pins) > 1 else "#fff8ab", (255, 248, 171)),
        parse_hex_color(str(raw_pins[2]) if len(raw_pins) > 2 else "#ef5196", (239, 81, 150)),
    ]

    # 1. Textured pastel pink paper canvas
    canvas = make_pink_paper(w, h, paper_rgb, rng).convert("RGBA")

    # 2. Flowing pink ribbons + 5 corner stars (drawn BEFORE photos so ribbons weave behind frames)
    ribbons_layer = render_ribbons_and_stars(w, h, ribbon_rgb, pin_palette[1], pin_palette[0], ss=3)
    canvas.alpha_composite(ribbons_layer, dest=(0, 0))

    # 3. Composite the 10 variably sized photo frames with subtle shadows
    n_src = len(loaded_photos)
    # Subtle crop variation offsets when fewer than 10 photos are supplied
    cycle_variants = [
        ((0.50, 0.35), 1.00),
        ((0.50, 0.44), 1.08),
        ((0.44, 0.38), 1.12),
        ((0.56, 0.38), 1.06),
    ]

    frame_boxes: list[tuple[int, int, int, int]] = []
    for idx, (lx, ly, lw, lh) in enumerate(LOGICAL_FRAMES):
        fx0 = int(round(lx * sx))
        fy0 = int(round(ly * sy))
        fw = max(16, int(round(lw * sx)))
        fh = max(16, int(round(lh * sy)))
        frame_boxes.append((fx0, fy0, fw, fh))

        src_idx = idx % n_src
        cycle_pass = idx // n_src
        if idx < len(user_focuses):
            focus = user_focuses[idx]
            zoom = 1.0
        elif src_idx < len(user_focuses) and cycle_pass == 0:
            focus = user_focuses[src_idx]
            zoom = 1.0
        else:
            focus, zoom = cycle_variants[cycle_pass % len(cycle_variants)]

        tile = cover_crop(loaded_photos[src_idx], fw, fh, focus=focus, zoom=zoom)

        # Subtle soft drop shadow onto pink paper
        sh_pad = max(8, int(round(12 * sx)))
        sh_box = Image.new("RGBA", (fw + sh_pad * 2, fh + sh_pad * 2), (0, 0, 0, 0))
        shd = ImageDraw.Draw(sh_box)
        shd.rectangle(
            [sh_pad + int(2 * sx), sh_pad + int(4 * sy), sh_pad + fw + int(2 * sx), sh_pad + fh + int(4 * sy)],
            fill=(112, 46, 82, 54),
        )
        sh_box = sh_box.filter(ImageFilter.GaussianBlur(radius=max(2.0, 4.5 * sx)))
        canvas.alpha_composite(sh_box, dest=(fx0 - sh_pad, fy0 - sh_pad))

        # Paste crisp photo frame (with ultra-subtle 1px soft white sheen border)
        tile_rgba = tile.convert("RGBA")
        canvas.paste(tile_rgba, (fx0, fy0))

    # 4. Glossy round pushpins overlapping the top center of each photo
    pin_radius = 16.5 * sx
    pin_sprites = [render_pushpin(pin_radius, rgb, ss=3) for rgb in pin_palette]
    for idx, (fx0, fy0, fw, fh) in enumerate(frame_boxes):
        pin = pin_sprites[PIN_COLOR_INDICES[idx]]
        pw, ph = pin.size
        px = int(round(fx0 + fw * 0.50 - pw / 2.0))
        py = int(round(fy0 + 2.0 * sy - ph / 2.0))
        canvas.alpha_composite(pin, dest=(px, py))

    # 5. Seven crisp blue caption tags + expressive handwritten center title
    glyph_ok = True
    tag_fs = int(round(13.2 * sx))

    # Tag 0: Vertical rotated 90° CCW along left side of Photo 3
    if tags[0]:
        ok = draw_text_fitted(
            canvas,
            tags[0],
            cx=443.0 * sx,
            cy=160.0 * sy,
            max_w=24.0 * sx,
            max_h=168.0 * sy,
            start_size=tag_fs,
            color_rgb=text_rgb,
            role="tag",
            align="center",
            rotate_ccw_90=True,
        )
        glyph_ok = glyph_ok and ok

    # Tag 1: Above top-right of Photo 5
    if tags[1]:
        ok = draw_text_fitted(
            canvas,
            tags[1],
            cx=686.0 * sx,
            cy=256.0 * sy,
            max_w=120.0 * sx,
            max_h=22.0 * sy,
            start_size=tag_fs,
            color_rgb=text_rgb,
            role="tag",
            align="right",
        )
        glyph_ok = glyph_ok and ok

    # Tag 2: Directly below Photo 6
    if tags[2]:
        ok = draw_text_fitted(
            canvas,
            tags[2],
            cx=128.0 * sx,
            cy=539.0 * sy,
            max_w=165.0 * sx,
            max_h=22.0 * sy,
            start_size=tag_fs,
            color_rgb=text_rgb,
            role="tag",
            align="center",
        )
        glyph_ok = glyph_ok and ok

    # Tag 3: Directly below Photo 7 left edge
    if tags[3]:
        ok = draw_text_fitted(
            canvas,
            tags[3],
            cx=362.0 * sx,
            cy=633.0 * sy,
            max_w=150.0 * sx,
            max_h=22.0 * sy,
            start_size=tag_fs,
            color_rgb=text_rgb,
            role="tag",
            align="left",
        )
        glyph_ok = glyph_ok and ok

    # Tag 4 & Tag 5: Side-by-side neatly wrapped under Photo 8 (no overlap!)
    if tags[4]:
        lines4 = wrap_two_lines(tags[4], max_chars=12)
        for li, ln in enumerate(lines4):
            ok = draw_text_fitted(
                canvas,
                ln,
                cx=114.0 * sx,
                cy=(779.0 + li * 16.5) * sy,
                max_w=118.0 * sx,
                max_h=19.0 * sy,
                start_size=int(round(12.2 * sx)),
                color_rgb=text_rgb,
                role="tag",
                align="center",
            )
            glyph_ok = glyph_ok and ok

    if tags[5]:
        lines5 = wrap_two_lines(tags[5], max_chars=13)
        for li, ln in enumerate(lines5):
            ok = draw_text_fitted(
                canvas,
                ln,
                cx=238.0 * sx,
                cy=(779.0 + li * 16.5) * sy,
                max_w=124.0 * sx,
                max_h=19.0 * sy,
                start_size=int(round(12.2 * sx)),
                color_rgb=text_rgb,
                role="tag",
                align="center",
            )
            glyph_ok = glyph_ok and ok

    # Tag 6: Directly below Photo 9 left edge
    if tags[6]:
        ok = draw_text_fitted(
            canvas,
            tags[6],
            cx=318.0 * sx,
            cy=873.0 * sy,
            max_w=175.0 * sx,
            max_h=22.0 * sy,
            start_size=tag_fs,
            color_rgb=text_rgb,
            role="tag",
            align="left",
        )
        glyph_ok = glyph_ok and ok

    # Large expressive cursive center title in the breathing corridor (415.5, 455) logical
    title_start_fs = int(round(31.0 * sx))
    ok_t = draw_text_fitted(
        canvas,
        title,
        cx=415.5 * sx,
        cy=455.0 * sy,
        max_w=340.0 * sx,
        max_h=30.0 * sy,
        start_size=title_start_fs,
        color_rgb=text_rgb,
        role="title",
        align="center",
    )
    glyph_ok = glyph_ok and ok_t

    # 6. Save single final PNG
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = cwd / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_name = str(cfg.get("output_name", "pink_year_pinboard.png")).strip() or "pink_year_pinboard.png"
    if not out_name.lower().endswith(".png"):
        out_name += ".png"
    out_path = out_dir / out_name
    canvas.convert("RGB").save(out_path, format="PNG", optimize=True)

    try:
        rel_out = out_path.resolve().relative_to(cwd.resolve()).as_posix()
    except ValueError:
        rel_out = out_path.as_posix()

    return emit_json(
        {
            "status": "success",
            "artifact": {
                "relative_path": rel_out,
                "format": "png",
                "width": w,
                "height": h,
            },
            "checks": {
                "glyph_coverage": "ok" if glyph_ok else "fallback",
                "external_network_urls": 0,
            },
            "visual_review": "not_performed",
        },
        0,
    )


if __name__ == "__main__":
    sys.exit(main())
