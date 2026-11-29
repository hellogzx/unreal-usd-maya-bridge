"""Read-only validation of the optional UE USD source report, without host APIs."""

import json
import math
from collections import Counter
from pathlib import Path, PurePosixPath

from .package import sha256_file
from .usd_options import normalize_options, choose_geometry
from .camera_math import validate_camera

FORMAT = "ue-maya-usd-previs"
VERSION = 4


def inspect_package(scene, resolved_layers=None):
    scene = Path(scene).expanduser().resolve()
    report = {"status": "missing", "errors": [], "warnings": [], "manifest": None}
    manifest = scene.parent / "usd_manifest.json"
    # Other USD files remain independent of a neighbouring UE package report.
    if scene.name != "scene.usda" or not manifest.exists():
        return report
    report["manifest"] = str(manifest)
    report["status"] = "invalid"
    try:
        if manifest.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("Source report exceeds the 16 MiB limit.")
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise ValueError("Unrecognized UE source report format.")
        if type(data.get("version")) is not int or data["version"] not in (1, 2, 3, VERSION):
            raise ValueError("Unsupported source report version.")
        if any(
            not isinstance(data.get(key, "Unknown"), str)
            for key in ("engine_version", "created_utc", "geometry_source")
        ):
            raise ValueError("Invalid version, time or geometry description in the source report.")
        if data.get("root_layer") != "scene.usda":
            raise ValueError("Source report root USD path does not match.")
        if (scene.parent / "EXPORT_FAILED.txt").exists():
            raise ValueError("This folder is marked as a failed export. Export it again.")
        files = data.get("files")
        actors, assets, skipped = data.get("actors"), data.get("assets"), data.get("skipped")
        if not isinstance(files, dict) or "scene.usda" not in files or not files:
            raise ValueError("Source report is missing the root file checksum.")
        if (
            not isinstance(actors, list)
            or not actors
            or not isinstance(assets, dict)
            or (not assets and data["version"] < 4)
            or not isinstance(skipped, list)
        ):
            raise ValueError("Source report has incomplete actor, asset or skip lists.")
        actor_ids = set()
        for actor in actors:
            if not isinstance(actor, dict) or not all(
                isinstance(actor.get(key), str) and actor[key] for key in ("actor", "label")
            ):
                raise ValueError("Invalid actor in the source report.")
            if actor["actor"] in actor_ids:
                raise ValueError("Duplicate actor in the source report.")
            actor_ids.add(actor["actor"])
        placements = data.get("placements") if data["version"] >= 2 else actors
        if not isinstance(placements, list) or (not placements and data["version"] < 4):
            raise ValueError("Source report is missing placement records.")
        placement_ids, prim_ids, component_ids = set(), set(), set()
        for item in placements:
            if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) and item[key]
                for key in ("actor", "label", "mesh", "prim")
            ):
                raise ValueError("Invalid placement in the source report.")
            identity = item.get("id") if data["version"] >= 2 else item["actor"]
            if (
                not isinstance(identity, str)
                or not identity
                or identity in placement_ids
                or item["prim"] in prim_ids
                or item["mesh"] not in assets
                or item["actor"] not in actor_ids
            ):
                raise ValueError("Source report has duplicate placements or missing actors/assets.")
            if data["version"] >= 2:
                if not isinstance(item.get("component"), str) or not item["component"]:
                    raise ValueError("Placement record is missing the component path.")
                index = item.get("instance_index")
                if index is not None and (type(index) is not int or index < 0):
                    raise ValueError("Invalid instance index in the placement record.")
                component_ids.add(item["component"])
                matrix = item.get("matrix")
                if (
                    not isinstance(matrix, list)
                    or len(matrix) != 4
                    or any(
                        not isinstance(row, list)
                        or len(row) != 4
                        or any(
                            type(value) not in (int, float) or not math.isfinite(value)
                            for value in row
                        )
                        for row in matrix
                    )
                ):
                    raise ValueError("Placement record is missing a valid world matrix.")
            placement_ids.add(identity)
            prim_ids.add(item["prim"])
        for item in skipped:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("reasons"), list)
                or not all(isinstance(s, str) for s in item["reasons"])
            ):
                raise ValueError("Invalid skip record in the source report.")
        checked = set()
        for name, checksum in files.items():
            if not isinstance(name, str) or "\\" in name or ":" in name:
                raise ValueError("Invalid file path in the source report.")
            relative = PurePosixPath(name)
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or relative.suffix not in (".usd", ".usda", ".usdc")
            ):
                raise ValueError(
                    "USD files recorded in the source report must be inside the delivery package."
                )
            path = (scene.parent / name).resolve()
            try:
                path.relative_to(scene.parent)
            except ValueError:
                raise ValueError("A source report path escapes the delivery package.")
            if (
                not isinstance(checksum, str)
                or len(checksum) != 64
                or any(c not in "0123456789abcdef" for c in checksum)
            ):
                raise ValueError("Invalid file checksum: " + name)
            if not path.is_file() or sha256_file(path) != checksum:
                raise ValueError("USD file is missing or differs from its export record: " + name)
            checked.add(path)
        for asset in assets.values():
            if not isinstance(asset, dict) or asset.get("file") not in files:
                raise ValueError(
                    "An asset in the source report is missing from the file checksums."
                )
        if resolved_layers is not None:
            for layer in resolved_layers:
                if Path(layer).resolve() not in checked:
                    raise ValueError(
                        "USD references a dependency layer not covered by package checksums: "
                        + layer
                    )
        scope = data.get("scope", {})
        if not isinstance(scope, dict) or scope.get("mode", "explicit") not in (
            "selection",
            "loaded",
            "explicit",
        ):
            raise ValueError("Unsupported export scope in the source report.")
        statistics = data.get("statistics", {})
        if not isinstance(statistics, dict):
            raise ValueError("Invalid geometry statistics in the source report.")
        if data["version"] >= 2:
            if any(
                type(statistics.get(key)) is not int or statistics[key] < 0
                for key in ("unique_triangles", "placed_triangles", "unique_vertices")
            ):
                raise ValueError("Invalid triangle or vertex statistics in the source report.")
            asset_stats = statistics.get("assets")
            if not isinstance(asset_stats, dict) or set(asset_stats) != set(assets):
                raise ValueError("Asset statistics do not match the source report asset list.")
            placement_counts = Counter(p["mesh"] for p in placements)
            for key, item in asset_stats.items():
                if not isinstance(item, dict) or any(
                    type(item.get(field)) is not int or item[field] < 0
                    for field in ("triangles", "vertices", "lod_count", "placements", "lod_index")
                ):
                    raise ValueError("Invalid asset geometry statistics in the source report.")
                if item["placements"] != placement_counts[key]:
                    raise ValueError("Asset placement statistics do not match the placement list.")
            if statistics["unique_triangles"] != sum(
                item["triangles"] for item in asset_stats.values()
            ) or statistics["placed_triangles"] != sum(
                item["triangles"] * item["placements"] for item in asset_stats.values()
            ):
                raise ValueError("Total triangle count does not match the asset statistics.")
        options = None
        if data["version"] >= 3:
            if "options" not in data:
                raise ValueError("Source report is missing geometry settings.")
            options = normalize_options(data["options"])
            if data["version"] == 3:
                options["include_cameras"] = False
            for key, stat in statistics["assets"].items():
                choice = stat.get("geometry_choice")
                if not isinstance(choice, dict) or type(choice.get("nanite")) is not bool:
                    raise ValueError("Source report is missing the actual geometry selection.")
                expected = choose_geometry(stat["lod_count"], choice["nanite"], options)
                if (
                    choice != expected
                    or stat["lod_index"] != choice["effective_lod"]
                    or assets[key].get("geometry_choice") != choice
                ):
                    raise ValueError(
                        "Source report geometry selection does not match its settings."
                    )
                filename = assets[key]["file"]
                if Path(filename).suffix != "." + options["asset_format"]:
                    raise ValueError("Asset extension does not match the selected format.")
                if options["asset_format"] == "usdc":
                    with (scene.parent / filename).open("rb") as stream:
                        header = stream.read(16)
                    if (
                        len(header) != 16
                        or header[:8] != b"PXR-USDC"
                        or tuple(header[8:11]) > (0, 8, 0)
                    ):
                        raise ValueError(
                            "USDC encoding or Crate version is outside the locally validated Maya 2023 range."
                        )
            for placement in placements:
                if (
                    placement.get("geometry_choice")
                    != statistics["assets"][placement["mesh"]]["geometry_choice"]
                ):
                    raise ValueError("Placement geometry choice differs from its asset.")
            metrics = data.get("metrics")
            if not isinstance(metrics, dict) or any(
                type(metrics.get(key)) is not int or metrics[key] < 0
                for key in ("usd_bytes", "geometry_bytes")
            ):
                raise ValueError("Invalid file size statistics in the source report.")
            seconds = metrics.get("usd_export_seconds")
            if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0:
                raise ValueError("Invalid export duration in the source report.")
        cameras = data.get("cameras", []) if data["version"] >= 4 else []
        if not isinstance(cameras, list):
            raise ValueError("Invalid source camera list.")
        camera_ids, camera_paths = set(), set()
        for camera in cameras:
            validate_camera(camera, require_source=True)
            if (
                camera["actor"] not in actor_ids
                or camera["id"] in camera_ids
                or camera["prim"] in camera_paths
                or camera["prim"] in prim_ids
            ):
                raise ValueError("Source camera list has duplicate or missing actors.")
            camera_ids.add(camera["id"])
            camera_paths.add(camera["prim"])
        if data["version"] >= 4 and (not placements and not cameras):
            raise ValueError("The delivery package contains no geometry or cameras.")
        if cameras and not options.get("include_cameras"):
            raise ValueError("Camera list does not match the export settings.")
        report.update(
            status="verified",
            engine_version=data.get("engine_version", "Unknown"),
            created_utc=data.get("created_utc", "Unknown"),
            scope=scope,
            actor_count=len(actors),
            placement_count=len(placements),
            component_count=len(component_ids),
            instance_count=sum(p.get("instance_index") is not None for p in placements),
            asset_count=len(assets),
            skipped_count=len(skipped),
            statistics=statistics,
            options=options,
            metrics=data.get("metrics", {}),
            cameras=cameras,
            camera_count=len(cameras),
            skipped=skipped,
            actors=actors,
            placements=placements,
            geometry_source=data.get("geometry_source", "Unknown"),
        )
        if skipped:
            report["warnings"].append(
                "UE export was partially complete, with {} skipped items (actors, components or instances).".format(
                    len(skipped)
                )
            )
        if options:
            proxy = sum(
                s["placements"]
                for s in statistics["assets"].values()
                if s["geometry_choice"]["nanite"]
            )
            fallback = sum(
                s["geometry_choice"]["lod_fallback"] for s in statistics["assets"].values()
            )
            if proxy:
                report["warnings"].append(
                    "{} placements use approximate Nanite render proxies. Full Nanite source geometry was not exported.".format(
                        proxy
                    )
                )
            if fallback:
                report["warnings"].append(
                    "{} assets fell back to LOD0 because the requested LOD was unavailable.".format(
                        fallback
                    )
                )
        if scope.get("mode") == "loaded":
            report["warnings"].append(
                "Export covers actors loaded at the time only. Unloaded cells or data layers may be absent."
            )
    except (OSError, ValueError, TypeError, KeyError) as exc:
        report["errors"].append(str(exc))
    return report
