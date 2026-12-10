"""Asset path resolution (source tree and PyInstaller bundles) and custom wallet icon management."""
from __future__ import annotations

import sys
import logging
import unicodedata
import re
from pathlib import Path

logger = logging.getLogger("financetracker.services.resources")

ASSETS_DIR_NAME = "assets"


def base_dir() -> Path:
    """Return the resource root: `sys._MEIPASS` inside a frozen PyInstaller bundle,
    otherwise the project root directory containing `main.py`."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def asset_path(name: str) -> Path:
    """Return the full path to a bundled file inside `assets/` (e.g. `asset_path('splash.png')`)."""
    return base_dir() / ASSETS_DIR_NAME / name


def normalize_wallet_name(name: str) -> str:
    """Fold accents/case and collapse non-alphanumeric runs to underscores for preset icon lookup."""
    normalized = unicodedata.normalize("NFD", str(name or "").casefold())
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")


def remove_flat_background(image, tolerance: int = 28):
    """Strip a uniform opaque background matching the four corner pixels into transparency."""
    from PIL import Image, ImageChops
    rgba = image.convert("RGBA")
    corners = [rgba.getpixel(p) for p in ((0, 0), (rgba.width - 1, 0),
                                          (0, rgba.height - 1), (rgba.width - 1, rgba.height - 1))]
    base = corners[0]
    if base[3] < 250 or any(max(abs(a - b) for a, b in zip(c[:3], base[:3])) > tolerance
                            for c in corners):
        return rgba                                   # already transparent or non-uniform background
    diff = ImageChops.difference(rgba.convert("RGB"), Image.new("RGB", rgba.size, base[:3]))
    r, g, b = diff.split()
    distance = ImageChops.lighter(ImageChops.lighter(r, g), b)
    keep = distance.point(lambda v: 0 if v <= tolerance else 255)
    rgba.putalpha(ImageChops.multiply(rgba.getchannel("A"), keep))
    return rgba


def resolve_wallet_icon_path(database_path: Path, wallet_id: str, wallet_name: str) -> Path | None:
    """Locate a user-uploaded wallet icon (`wallet_icons/<id>.png`) or a bundled name-matched fallback."""
    user_icon = Path(database_path).parent / "wallet_icons" / f"{wallet_id}.png"
    candidates = [user_icon, asset_path("wallets") / f"{normalize_wallet_name(wallet_name)}.png"]
    return next((path for path in candidates if path.is_file()), None)


def resolve_wallet_icon(database_path: Path, wallet_id: str, wallet_name: str):
    """Load the wallet's icon as a 28x28 `CTkImage`, or return None if unavailable."""
    path = resolve_wallet_icon_path(database_path, wallet_id, wallet_name)
    if path is not None:
        try:
            from PIL import Image
            import customtkinter as ctk
            image = Image.open(path)
            image.load()
            return ctk.CTkImage(light_image=image, dark_image=image, size=(28, 28))
        except Exception:
            logger.debug("Το εικονίδιο λογαριασμού δεν φορτώθηκε: %s", path, exc_info=True)
    return None


def save_wallet_icon(database_path: Path, wallet_id: str, source_path: Path) -> Path:
    """Center-crop and resize `source_path` to a 64x64 RGBA PNG stored alongside the database."""
    folder = Path(database_path).parent / "wallet_icons"
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / f"{wallet_id}.png"
    from PIL import Image, ImageOps
    with Image.open(source_path) as image:
        image.load()
        processed = ImageOps.fit(image.convert("RGBA"), (64, 64), method=Image.Resampling.LANCZOS)
        processed.save(destination, format="PNG")
    return destination


def remove_wallet_icon(database_path: Path, wallet_id: str) -> None:
    """Delete any custom icon stored for `wallet_id`."""
    path = Path(database_path).parent / "wallet_icons" / f"{wallet_id}.png"
    if path.is_file():
        path.unlink()
