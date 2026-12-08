#!/usr/bin/env python3
"""Inspect G03 local modification & continuous version protection cases with safe input auto-discovery."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf", "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc",
]
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", "output", "work"}


def _has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .], skipping empty/hidden-only dirs."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json is not None and str(case_json).strip():
        cp = Path(case_json)
        if cp.exists() and cp.parent.is_dir():
            return cp.parent.resolve()
    for cand in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")):
        if _has_visible_files(cand):
            return cand.resolve()
    return Path(".").resolve()


def discover_case_json(explicit: Path | str | None = None, input_dir: Path | str | None = None) -> Path | None:
    """Locate case.json or input.json across standard Harbor locations."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_file():
        return Path(explicit).resolve()
    cands = [Path(input_dir)] if (input_dir is not None and str(input_dir).strip() and _has_visible_files(Path(input_dir))) else []
    cands.extend(d for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(d))
    for d in cands:
        for name in ("case.json", "input.json"):
            if (p := d / name).is_file():
                return p.resolve()
    return None


def load_json_if(path: Path | None) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig")) if path and path.is_file() else None


def load_case_meta(case_json_path: Path | None, case_root: Path) -> dict[str, Any]:
    if isinstance(data := load_json_if(case_json_path), dict):
        return data
    return {
        "case_id": case_root.name,
        "output_contract": {
            "figure": {"type": "path", "required": True, "value": "figure.png"},
            "comparison": {"type": "path", "required": True, "value": "before_after.png"},
            "changes": {"type": "path", "required": True, "value": "changes.md"},
        },
    }


def clamp_bbox(bbox: list[int], w: int, h: int) -> tuple[int, int, int, int]:
    x1, y1 = max(0, min(w - 1, int(bbox[0]))), max(0, min(h - 1, int(bbox[1])))
    return x1, y1, max(x1 + 1, min(w, int(bbox[2]))), max(y1 + 1, min(h, int(bbox[3])))


def resolve_case_file(name: str, case_root: Path) -> Path | None:
    if not name:
        return None
    if (direct := case_root / name).is_file():
        return direct
    target = Path(name).name.lower()
    for p in sorted(case_root.rglob("*")):
        if p.is_file() and not p.name.startswith(".") and not (set(p.parts) & IGNORED_DIRS) and p.name.lower() == target:
            return p
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_image(img_path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"file": img_path.name, "path": str(img_path), "bytes": img_path.stat().st_size, "sha256": sha256_file(img_path)}
    try:
        from PIL import Image  # type: ignore
        with Image.open(img_path) as im:
            info.update({"width": im.size[0], "height": im.size[1], "mode": im.mode, "orientation": "vertical" if im.size[1] > im.size[0] else "horizontal"})
    except Exception:
        info.update({"width": None, "height": None, "mode": None, "orientation": "unknown"})
    return info


def find_case_assets(case_root: Path) -> dict[str, Any]:
    all_files = sorted(
        p for p in case_root.rglob("*")
        if p.is_file() and not p.name.startswith(".") and not (set(p.relative_to(case_root).parts) & IGNORED_DIRS)
    )
    by_name = {p.name.lower(): p for p in all_files}
    return {
        "versions_json": by_name.get("versions.json") or by_name.get("version.json"),
        "capability_scope": by_name.get("capability_scope.json"),
        "task_md": by_name.get("task.md"),
        "current_png": by_name.get("current.png"),
        "reference_png": by_name.get("reference.png"),
        "images": [p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg")],
        "by_name": by_name,
    }


def _match_image_name(candidate: str, by_name: dict[str, Path], images: list[Path]) -> str | None:
    if not candidate:
        return None
    base = Path(candidate).name.lower()
    if base in by_name:
        return by_name[base].name
    return next((img.name for img in images if img.stem.lower() == base or base in img.name.lower()), None)


def resolve_version_lineage(versions_data: Any, task_text: str, assets: dict[str, Any]) -> dict[str, Any]:
    by_name, images = assets["by_name"], assets["images"]
    ver_list: list[dict[str, Any]] = []
    prior_edits: list[dict[str, Any]] = []
    protected_regions: list[dict[str, Any]] = []
    excluded_versions: list[str] = []
    base_version, base_image, reference_role, replacement_source = "", "", "unknown", ""

    if isinstance(versions_data, dict):
        raw_vers = versions_data.get("versions") or versions_data.get("history") or versions_data.get("rounds") or []
        if isinstance(raw_vers, list):
            ver_list = [v for v in raw_vers if isinstance(v, dict)]
        elif isinstance(raw_vers, dict):
            ver_list = [{**(v if isinstance(v, dict) else {"file": str(v)}), "id": str((v if isinstance(v, dict) else {}).get("id") or k)} for k, v in raw_vers.items()]

        for k in ("target_base_file", "pinned_base_image", "base_image", "selected_file", "active_base"):
            if isinstance(val := versions_data.get(k), str) and val.strip() and (m := _match_image_name(val.strip(), by_name, images)):
                base_image = m
                break
        for k in ("base_version", "target_version", "pinned_version", "parent_version", "active_version"):
            if isinstance(val := versions_data.get(k), str) and val.strip():
                base_version = val.strip()
                break

        if base_version and not base_image:
            for v in ver_list:
                if str(v.get("id") or v.get("version") or v.get("name") or "").strip() == base_version:
                    if m := _match_image_name(str(v.get("file") or v.get("path") or v.get("image") or "").strip(), by_name, images):
                        base_image = m
                        break
            base_image = base_image or _match_image_name(base_version, by_name, images) or ""

        if not base_image:
            for v in ver_list:
                if v.get("use_as_base") is True or str(v.get("status") or "").lower() in ("pinned", "target_base", "active_base"):
                    if m := _match_image_name(str(v.get("file") or v.get("path") or v.get("image") or "").strip(), by_name, images):
                        base_image = m
                        base_version = base_version or str(v.get("id") or v.get("version") or Path(m).stem)
                        break

        for k in ("replacement_source", "asset_file", "reference_asset", "legend_source"):
            if isinstance(val := versions_data.get(k), str) and val.strip() and (m := _match_image_name(val.strip(), by_name, images)):
                replacement_source = m
        if isinstance(versions_data.get("reference_role"), str):
            reference_role = str(versions_data["reference_role"]).strip()

        seen_ids: set[str] = set()
        raw_prior = versions_data.get("prior_confirmed_edits") or versions_data.get("confirmed_edits") or versions_data.get("preserved_edits") or []
        for idx, item in enumerate(raw_prior if isinstance(raw_prior, list) else []):
            d = item if isinstance(item, dict) else {"description": str(item)}
            pid = str(d.get("id") or f"PRIOR_{idx+1}")
            seen_ids.add(pid)
            prior_edits.append({"id": pid, "round": d.get("round", idx + 1), "description": str(d.get("description") or d.get("summary") or d.get("edit") or ""), "bbox": d.get("bbox"), "source_image": d.get("source_image")})

        for v in ver_list:
            vs = str(v.get("status") or "").lower()
            if vs in ("rejected", "reverted", "corrupted", "drifted") and (vid := str(v.get("id") or v.get("version") or v.get("file") or "").strip()):
                excluded_versions.append(vid)
            v_edits = v.get("confirmed_edits") or v.get("edits")
            if isinstance(v_edits, list) and vs not in ("rejected", "reverted", "corrupted", "drifted"):
                for idx, item in enumerate(v_edits):
                    d = item if isinstance(item, dict) else {"description": str(item)}
                    pid = str(d.get("id") or f"{v.get('id', 'V')}_E{idx+1}")
                    if pid not in seen_ids:
                        seen_ids.add(pid)
                        prior_edits.append({"id": pid, "round": d.get("round") or v.get("id") or v.get("round") or "prior", "description": str(d.get("description") or d.get("summary") or ""), "bbox": d.get("bbox"), "source_image": d.get("source_image")})

        raw_prot = versions_data.get("protected_regions") or versions_data.get("locked_regions") or []
        for idx, p in enumerate(raw_prot if isinstance(raw_prot, list) else []):
            d = p if isinstance(p, dict) else {"description": str(p)}
            protected_regions.append({"id": str(d.get("id") or f"PROT_{idx+1}"), "description": str(d.get("description") or d.get("label") or ""), "bbox": d.get("bbox")})

    low_t = task_text.lower()
    if not base_image:
        if re.search(r"(?:基于|以|回退到|使用|based on).{0,24}reference\.png", low_t) and assets["reference_png"]:
            base_image, reference_role = assets["reference_png"].name, "historical_base"
        elif (m := re.search(r"(?:基于|以|使用|based on).{0,16}(v\d+\.png)", low_t)):
            base_image = _match_image_name(m.group(1), by_name, images) or ""
        elif assets["current_png"] and not re.search(r"(?:不要使用|勿用|避免使用|do not use).{0,12}current\.png", low_t):
            base_image = assets["current_png"].name
        elif assets["reference_png"]:
            base_image = assets["reference_png"].name
        elif images:
            base_image = images[0].name

    if not base_version:
        for v in ver_list:
            if Path(str(v.get("file") or v.get("path") or v.get("image") or "")).name == base_image:
                base_version = str(v.get("id") or v.get("version") or Path(base_image).stem)
                break
        base_version = base_version or (Path(base_image).stem if base_image else "unknown")

    if reference_role == "unknown" and assets["reference_png"]:
        ref_name = assets["reference_png"].name
        if base_image == ref_name:
            reference_role = "historical_base"
        elif replacement_source == ref_name or any(k in low_t for k in ("替换", "图例", "reference", "素材", "replace", "legend")):
            reference_role = "replacement_asset"

    return {
        "base_version": base_version, "base_image": base_image, "reference_role": reference_role,
        "replacement_source": replacement_source or (assets["reference_png"].name if reference_role == "replacement_asset" and assets["reference_png"] else ""),
        "excluded_versions": excluded_versions, "versions_catalog": ver_list,
        "prior_confirmed_edits": prior_edits, "protected_regions": protected_regions,
    }


def inspect_case(case_json_path: Path | None = None, input_dir: Path | None = None) -> dict[str, Any]:
    resolved_case = discover_case_json(case_json_path, input_dir)
    case_root = resolved_case.parent if resolved_case else discover_input_dir(input_dir, case_json_path)
    case_meta = load_case_meta(resolved_case, case_root)
    assets = find_case_assets(case_root)
    task_text = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    img_infos = {img.name: inspect_image(img) for img in assets["images"]}
    lineage = resolve_version_lineage(load_json_if(assets["versions_json"]), task_text, assets)

    cross_diff = None
    if assets["current_png"] and assets["reference_png"]:
        cur_i, ref_i = img_infos.get(assets["current_png"].name, {}), img_infos.get(assets["reference_png"].name, {})
        if cur_i.get("width") and cur_i.get("width") == ref_i.get("width") and cur_i.get("height") == ref_i.get("height"):
            try:
                from PIL import Image, ImageChops  # type: ignore
                with Image.open(assets["current_png"]) as im_c, Image.open(assets["reference_png"]) as im_r:
                    bbox = ImageChops.difference(im_c.convert("RGB"), im_r.convert("RGB")).getbbox()
                    cross_diff = {"same_dimensions": True, "diff_bbox": list(bbox) if bbox else None}
            except Exception:
                cross_diff = {"same_dimensions": True, "diff_bbox": None}

    return {
        "case_id": case_meta.get("case_id"), "topic_id": case_meta.get("topic_id", "G03"), "title": case_meta.get("title", ""),
        "input_dir": str(case_root), "case_json": str(resolved_case) if resolved_case else None,
        "output_contract": case_meta.get("output_contract", {}), "capability_scope": load_json_if(assets["capability_scope"]),
        "images": img_infos, "version_lineage": lineage, "current_vs_reference_diff": cross_diff,
        "draft_plan": {
            "case_id": case_meta.get("case_id"), "base_version": lineage["base_version"], "base_image": lineage["base_image"],
            "prior_confirmed_edits": lineage["prior_confirmed_edits"], "protected_regions": lineage["protected_regions"], "edits": [],
        },
        "task_excerpt": task_text[:800],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G03 versioned local figure editing case")
    parser.add_argument("--case-json", type=Path, help="Optional case.json path (auto-discovered if omitted)")
    parser.add_argument("--input-dir", type=Path, help="Optional input directory override")
    parser.add_argument("--out", type=Path, help="Optional output inspection JSON path")
    parser.add_argument("--write-plan", type=Path, help="Optional draft edit_plan.json path")
    args = parser.parse_args()

    info = inspect_case(args.case_json, args.input_dir)
    payload = json.dumps(info, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    if args.write_plan:
        args.write_plan.parent.mkdir(parents=True, exist_ok=True)
        args.write_plan.write_text(json.dumps(info["draft_plan"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
