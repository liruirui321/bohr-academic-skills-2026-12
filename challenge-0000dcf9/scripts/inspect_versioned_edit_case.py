#!/usr/bin/env python3
"""
Inspect a G03 local modification & continuous version protection case.
Parses case.json, task.md, versions.json, capability_scope.json, and all raster
inputs (current.png, reference.png, v*.png, assets) to pin the exact base version,
resolve reference.png's role, extract prior confirmed edits & protected regions,
and optionally emit a draft edit_plan.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def load_json_if(path: Path | None) -> Any:
    if not path or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def inspect_image(img_path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "file": img_path.name,
        "path": str(img_path),
        "bytes": img_path.stat().st_size,
        "sha256": sha256_file(img_path),
    }
    try:
        from PIL import Image  # type: ignore

        with Image.open(img_path) as im:
            info["width"], info["height"] = im.size
            info["mode"] = im.mode
            info["orientation"] = "vertical" if im.size[1] > im.size[0] else "horizontal"
    except Exception:
        info["width"], info["height"], info["mode"], info["orientation"] = None, None, None, "unknown"
    return info


def find_case_assets(case_root: Path) -> dict[str, Any]:
    all_files = sorted(p for p in case_root.rglob("*") if p.is_file())
    by_name = {p.name.lower(): p for p in all_files}
    images = [p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg") and "output" not in str(p)]
    return {
        "versions_json": by_name.get("versions.json") or by_name.get("version.json"),
        "capability_scope": by_name.get("capability_scope.json"),
        "task_md": by_name.get("task.md"),
        "current_png": by_name.get("current.png"),
        "reference_png": by_name.get("reference.png"),
        "images": images,
        "by_name": by_name,
    }


def _match_image_name(candidate: str, by_name: dict[str, Path], images: list[Path]) -> str | None:
    if not candidate:
        return None
    base = Path(candidate).name.lower()
    if base in by_name:
        return by_name[base].name
    for img in images:
        if img.stem.lower() == base or base in img.name.lower():
            return img.name
    return None


def resolve_version_lineage(
    versions_data: Any,
    task_text: str,
    assets: dict[str, Any],
) -> dict[str, Any]:
    by_name: dict[str, Path] = assets["by_name"]
    images: list[Path] = assets["images"]
    ver_list: list[dict[str, Any]] = []
    prior_edits: list[dict[str, Any]] = []
    protected_regions: list[dict[str, Any]] = []

    base_version = ""
    base_image = ""
    reference_role = "unknown"
    replacement_source = ""

    if isinstance(versions_data, dict):
        raw_vers = versions_data.get("versions") or versions_data.get("history") or versions_data.get("rounds") or []
        if isinstance(raw_vers, list):
            for v in raw_vers:
                if isinstance(v, dict):
                    ver_list.append(v)
        elif isinstance(raw_vers, dict):
            for k, v in raw_vers.items():
                entry = dict(v) if isinstance(v, dict) else {"file": str(v)}
                entry.setdefault("id", str(k))
                ver_list.append(entry)

        # Direct base file keys
        for k in ("target_base_file", "pinned_base_image", "base_image", "selected_file", "active_base"):
            val = versions_data.get(k)
            if isinstance(val, str) and val.strip():
                matched = _match_image_name(val.strip(), by_name, images)
                if matched:
                    base_image = matched
                    break

        # Version ID keys
        for k in ("base_version", "target_version", "pinned_version", "parent_version", "active_version"):
            val = versions_data.get(k)
            if isinstance(val, str) and val.strip():
                base_version = val.strip()
                break

        # Match base_version against version entries if base_image not resolved yet
        if base_version and not base_image:
            for v in ver_list:
                vid = str(v.get("id") or v.get("version") or v.get("name") or "").strip()
                if vid == base_version:
                    cand = str(v.get("file") or v.get("path") or v.get("image") or "").strip()
                    matched = _match_image_name(cand, by_name, images)
                    if matched:
                        base_image = matched
                        break
            if not base_image:
                matched = _match_image_name(base_version, by_name, images)
                if matched:
                    base_image = matched

        # Also check version entries flagged as target/pinned/active
        if not base_image:
            for v in ver_list:
                if v.get("use_as_base") is True or str(v.get("status") or "").lower() in ("pinned", "target_base", "active_base"):
                    cand = str(v.get("file") or v.get("path") or v.get("image") or "").strip()
                    matched = _match_image_name(cand, by_name, images)
                    if matched:
                        base_image = matched
                        base_version = base_version or str(v.get("id") or v.get("version") or Path(matched).stem)
                        break

        # Check explicit replacement source
        for k in ("replacement_source", "asset_file", "reference_asset", "legend_source"):
            val = versions_data.get(k)
            if isinstance(val, str) and val.strip():
                matched = _match_image_name(val.strip(), by_name, images)
                if matched:
                    replacement_source = matched

        if isinstance(versions_data.get("reference_role"), str):
            reference_role = str(versions_data["reference_role"]).strip()

        # Collect prior confirmed edits
        raw_prior = (
            versions_data.get("prior_confirmed_edits")
            or versions_data.get("confirmed_edits")
            or versions_data.get("preserved_edits")
            or []
        )
        if isinstance(raw_prior, list):
            for idx, item in enumerate(raw_prior):
                if isinstance(item, dict):
                    prior_edits.append(
                        {
                            "id": str(item.get("id") or f"PRIOR_{idx+1}"),
                            "round": item.get("round", idx + 1),
                            "description": str(item.get("description") or item.get("summary") or item.get("edit") or ""),
                            "bbox": item.get("bbox"),
                        }
                    )
                elif isinstance(item, str):
                    prior_edits.append({"id": f"PRIOR_{idx+1}", "round": idx + 1, "description": item, "bbox": None})
        for v in ver_list:
            v_edits = v.get("confirmed_edits") or v.get("edits")
            if isinstance(v_edits, list) and str(v.get("status") or "").lower() not in ("rejected", "reverted", "corrupted"):
                for idx, item in enumerate(v_edits):
                    if isinstance(item, dict):
                        prior_edits.append(
                            {
                                "id": str(item.get("id") or f"{v.get('id', 'V')}_E{idx+1}"),
                                "round": item.get("round") or v.get("id") or v.get("round") or "prior",
                                "description": str(item.get("description") or item.get("summary") or ""),
                                "bbox": item.get("bbox"),
                            }
                        )
                    elif isinstance(item, str):
                        prior_edits.append(
                            {"id": f"{v.get('id', 'V')}_E{idx+1}", "round": v.get("id") or "prior", "description": item, "bbox": None}
                        )

        raw_prot = versions_data.get("protected_regions") or versions_data.get("locked_regions") or []
        if isinstance(raw_prot, list):
            for idx, p in enumerate(raw_prot):
                if isinstance(p, dict):
                    protected_regions.append(
                        {
                            "id": str(p.get("id") or f"PROT_{idx+1}"),
                            "description": str(p.get("description") or p.get("label") or ""),
                            "bbox": p.get("bbox"),
                        }
                    )
                elif isinstance(p, str):
                    protected_regions.append({"id": f"PROT_{idx+1}", "description": p, "bbox": None})

    # Fallback inference from task.md when versions.json omits explicit file
    low_t = task_text.lower()
    if not base_image:
        if any(k in low_t for k in ("基于 reference.png", "以 reference.png 为底图", "回退到 reference", "使用历史版本 reference")):
            if assets["reference_png"]:
                base_image = assets["reference_png"].name
                reference_role = "historical_base"
        elif assets["current_png"]:
            base_image = assets["current_png"].name
        elif assets["reference_png"]:
            base_image = assets["reference_png"].name
        elif images:
            base_image = images[0].name

    if not base_version:
        for v in ver_list:
            cand = str(v.get("file") or v.get("path") or v.get("image") or "")
            if cand and Path(cand).name == base_image:
                base_version = str(v.get("id") or v.get("version") or Path(base_image).stem)
                break
        if not base_version:
            base_version = Path(base_image).stem if base_image else "unknown"

    if reference_role == "unknown" and assets["reference_png"]:
        ref_name = assets["reference_png"].name
        if base_image == ref_name:
            reference_role = "historical_base"
        elif replacement_source == ref_name or any(k in low_t for k in ("替换", "图例", "reference", "素材", "replace", "legend")):
            reference_role = "replacement_asset"

    return {
        "base_version": base_version,
        "base_image": base_image,
        "reference_role": reference_role,
        "replacement_source": replacement_source or (assets["reference_png"].name if reference_role == "replacement_asset" and assets["reference_png"] else ""),
        "versions_catalog": ver_list,
        "prior_confirmed_edits": prior_edits,
        "protected_regions": protected_regions,
    }


def inspect_case(case_json_path: Path) -> dict[str, Any]:
    case_meta = json.loads(case_json_path.read_text(encoding="utf-8"))
    case_root = case_json_path.parent
    assets = find_case_assets(case_root)
    versions_data = load_json_if(assets["versions_json"])
    cap_scope = load_json_if(assets["capability_scope"])
    task_text = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""

    img_infos = {img.name: inspect_image(img) for img in assets["images"]}
    lineage = resolve_version_lineage(versions_data, task_text, assets)

    # Check exact pixel diff between current.png and reference.png if same dimensions
    cross_diff = None
    if assets["current_png"] and assets["reference_png"]:
        cur_i = img_infos.get(assets["current_png"].name, {})
        ref_i = img_infos.get(assets["reference_png"].name, {})
        if cur_i.get("width") and cur_i.get("width") == ref_i.get("width") and cur_i.get("height") == ref_i.get("height"):
            try:
                from PIL import Image, ImageChops  # type: ignore

                with Image.open(assets["current_png"]) as im_c, Image.open(assets["reference_png"]) as im_r:
                    diff = ImageChops.difference(im_c.convert("RGB"), im_r.convert("RGB"))
                    bbox = diff.getbbox()
                    cross_diff = {"same_dimensions": True, "diff_bbox": list(bbox) if bbox else None}
            except Exception:
                cross_diff = {"same_dimensions": True, "diff_bbox": None}

    draft_plan = {
        "case_id": case_meta.get("case_id"),
        "base_version": lineage["base_version"],
        "base_image": lineage["base_image"],
        "prior_confirmed_edits": lineage["prior_confirmed_edits"],
        "protected_regions": lineage["protected_regions"],
        "edits": [],
    }

    return {
        "case_id": case_meta.get("case_id"),
        "topic_id": case_meta.get("topic_id"),
        "title": case_meta.get("title"),
        "output_contract": case_meta.get("output_contract"),
        "capability_scope": cap_scope,
        "images": img_infos,
        "version_lineage": lineage,
        "current_vs_reference_diff": cross_diff,
        "draft_plan": draft_plan,
        "task_excerpt": task_text[:800],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G03 versioned local figure editing case")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="Optional output inspection JSON path")
    parser.add_argument("--write-plan", type=Path, help="Optional draft edit_plan.json path")
    args = parser.parse_args()

    info = inspect_case(args.case_json)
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
