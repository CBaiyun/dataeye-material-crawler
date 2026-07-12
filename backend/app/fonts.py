"""可选译文字体枚举（Phase 2 译文贴图用）。

扫描 Windows 字体目录 + 当前默认字体所在目录，挑出「大概率可显示韩文」的字体，
返回 [{label, path}]，供前端「生成本地化视频」时按次选择译文字体（类似去字算法选择器）。

设计为防御式：目录不存在 / 扫描异常时，至少返回配置的默认字体一项，绝不抛错。
"""
from pathlib import Path

from .config import settings

# Windows 系统字体目录（大多数韩文字体都在这里）。
WINDOWS_FONTS_DIR = Path(r"C:\Windows\Fonts")

# 常见「韩文可显示」字体的文件名 → 友好标签（存在才会被加入）。
_KNOWN_KOREAN_FONTS: dict[str, str] = {
    "malgun.ttf": "Malgun Gothic（맑은 고딕）",
    "malgunbd.ttf": "Malgun Gothic Bold（맑은 고딕 굵게）",
    "malgunsl.ttf": "Malgun Gothic Semilight",
    "batang.ttc": "Batang（바탕）",
    "gulim.ttc": "Gulim（굴림）",
    "dotum.ttc": "Dotum（돋움）",
    "gungsuh.ttc": "Gungsuh（궁서）",
}

# 第三方韩文字体常见命名前缀（按通配匹配，存在才加入）。
_KOREAN_GLOB_PATTERNS = ("Nanum*", "NotoSansKR*", "NotoSerifKR*", "SourceHanSans*")
_FONT_SUFFIXES = (".ttf", ".otf", ".ttc")


def _label_for(path: Path) -> str:
    """优先用已知映射的友好标签，否则用文件名（不含扩展名）。"""
    return _KNOWN_KOREAN_FONTS.get(path.name.lower(), path.stem)


def _scan_dir(directory: Path, out: list[dict], seen: set[str]) -> None:
    """在一个目录里收集已知韩文字体 + 通配匹配的第三方韩文字体。"""
    try:
        if not directory.is_dir():
            return
    except OSError:
        return

    # 1) 已知字体（按固定文件名命中）。
    for fname in _KNOWN_KOREAN_FONTS:
        p = directory / fname
        try:
            if p.is_file():
                _add(p, out, seen)
        except OSError:
            continue

    # 2) 第三方韩文字体（按命名前缀通配）。
    for pattern in _KOREAN_GLOB_PATTERNS:
        try:
            for p in directory.glob(pattern):
                if p.is_file() and p.suffix.lower() in _FONT_SUFFIXES:
                    _add(p, out, seen)
        except OSError:
            continue


def _add(path: Path, out: list[dict], seen: set[str]) -> None:
    key = str(path).lower()
    if key in seen:
        return
    seen.add(key)
    out.append({"label": _label_for(path), "path": str(path)})


def list_korean_fonts() -> list[dict]:
    """返回 [{label, path}]，配置的默认字体永远排在第一位。"""
    out: list[dict] = []
    seen: set[str] = set()

    # 默认字体永远第一项（即便文件不存在也列出，便于用户察觉路径问题）。
    default_path = Path(settings.overlay_font_path)
    out.append({"label": f"默认 · {_label_for(default_path)}", "path": str(default_path)})
    seen.add(str(default_path).lower())

    # 扫描系统字体目录 + 默认字体所在目录。
    _scan_dir(WINDOWS_FONTS_DIR, out, seen)
    try:
        _scan_dir(default_path.parent, out, seen)
    except OSError:
        pass

    return out
