"""Read-only USD inspection and additive Maya operations. No scene resets."""

import json
import math
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

SUFFIXES = {".usd", ".usda", ".usdc"}


class ToolError(RuntimeError):
    pass


def _maya_path(filename):
    """Maya 2023 command flags can lose Unicode on non-Chinese Windows locales."""
    path = str(Path(filename).resolve())
    if path.isascii():
        return Path(path).as_posix()
    import os

    if os.name == "nt":
        import ctypes

        function = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
        function.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        function.restype = ctypes.c_uint
        buffer = ctypes.create_unicode_buffer(32768)
        size = function(path, buffer, len(buffer))
        if 0 < size < len(buffer) and buffer.value.isascii():
            # Windows aliases use uppercase .USD; the old USD registry's
            # extension lookup is case-sensitive even on Windows.
            short = Path(buffer.value)
            return short.with_suffix(short.suffix.lower()).as_posix()
    raise ToolError(
        "This Maya installation cannot safely pass this non-ASCII path. Move the complete USD package or tool to an ASCII-only path and try again."
    )


def environment():
    import maya.cmds as cmds

    version = cmds.about(version=True)
    from ue_maya_bridge.versions import require_supported_maya

    try:
        require_supported_maya(version)
    except ValueError as error:
        raise ToolError(str(error)) from error
    if not cmds.pluginInfo("mayaUsdPlugin", query=True, loaded=True):
        cmds.loadPlugin("mayaUsdPlugin", quiet=True)
    # Loading the Maya USD plugin also establishes its bundled USD SDK paths.
    import mayaUsd.lib  # noqa: F401
    from pxr import Usd

    return {
        "maya": str(version),
        "maya_usd": cmds.pluginInfo("mayaUsdPlugin", query=True, version=True),
        "usd_sdk": list(Usd.GetVersion()),
    }


def _value(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "path"):
        return value.path
    try:
        return [_value(v) for v in value]
    except TypeError:
        return str(value)


def inspect_file(filename):
    env = environment()
    from pxr import Usd, UsdGeom, UsdShade, UsdUtils

    path = Path(filename).expanduser().resolve()
    if path.suffix.lower() not in SUFFIXES:
        raise ToolError("Select a .usd, .usda or .usdc file.")
    if not path.is_file():
        raise ToolError("USD file not found: " + str(path))
    try:
        stage = Usd.Stage.Open(str(path))
    except Exception as exc:
        raise ToolError("Could not parse the USD file: " + str(exc)) from exc
    if not stage:
        raise ToolError("Could not open the USD stage.")
    report = dict(
        env,
        path=str(path),
        up_axis=str(UsdGeom.GetStageUpAxis(stage)),
        meters_per_unit=UsdGeom.GetStageMetersPerUnit(stage),
        meshes=0,
        instances=0,
        face_subsets=0,
        primitives=0,
        materials=[],
        cameras=[],
        camera_count=0,
        missing_assets=[],
        warnings=[],
        errors=[],
        native_errors=[],
        layers=[],
    )
    if hasattr(stage, "GetCompositionErrors"):
        report["errors"].extend(str(error) for error in stage.GetCompositionErrors())
    try:
        layers, assets, unresolved = UsdUtils.ComputeAllDependencies(str(path))
        report["layers"] = sorted(set(str(layer.realPath or layer.identifier) for layer in layers))
        for asset in sorted(set(str(p) for p in unresolved)):
            if Path(asset).suffix.lower() in SUFFIXES:
                report["errors"].append("Missing USD dependency: " + asset)
            else:
                report["missing_assets"].append(asset)
        if report["missing_assets"]:
            report["warnings"].append(
                "Missing or unresolved textures/assets: {}.".format(len(report["missing_assets"]))
            )
    except Exception as exc:
        report["errors"].append("Could not complete the dependency check: " + str(exc))

    # Version one is deliberately limited to the unit/axis combination verified
    # against this installation. Neither path changes Maya's global units.
    if report["up_axis"] != "Y" or not math.isclose(report["meters_per_unit"], 0.01, abs_tol=1e-9):
        report["errors"].append(
            "USD must use Y-up and centimeters (metersPerUnit=0.01). Convert it in the source application first."
        )

    bound_materials = set()
    for prim in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies()):
        report["primitives"] += 1
        prim_type = str(prim.GetTypeName())
        if prim_type and prim_type not in {
            "Mesh",
            "Xform",
            "Scope",
            "Material",
            "Shader",
            "NodeGraph",
            "GeomSubset",
            "Camera",
        }:
            report["native_errors"].append(
                "Native import does not support object type {}: {}".format(
                    prim_type, prim.GetPath()
                )
            )
        if not hasattr(stage, "GetCompositionErrors") and not prim.IsInstanceProxy():
            report["errors"].extend(str(error) for error in prim.GetPrimIndex().localErrors)
        if prim.IsInstance():
            report["instances"] += 1
        if prim.IsA(UsdGeom.Mesh):
            report["meshes"] += 1
            mesh = UsdGeom.Mesh(prim)
            if mesh.GetPointsAttr().ValueMightBeTimeVarying():
                report["native_errors"].append(
                    "Only static meshes are supported. Animation detected: " + str(prim.GetPath())
                )
            bindings = [UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()[0]]
            subsets = UsdShade.MaterialBindingAPI(prim).GetMaterialBindSubsets()
            report["face_subsets"] += len(subsets)
            for subset in subsets:
                bindings.append(UsdShade.MaterialBindingAPI(subset).ComputeBoundMaterial()[0])
            for material in bindings:
                if material:
                    bound_materials.add(str(material.GetPath()))
        # Transform animation is excluded too: importing a static snapshot must
        # not masquerade as transferring animation.
        for attr in prim.GetAttributes():
            if str(attr.GetName()).startswith("xformOp:") and attr.ValueMightBeTimeVarying():
                report["native_errors"].append(
                    "Transform animation detected: " + str(prim.GetPath())
                )
                break
    geometry_errors = list(report["native_errors"])
    # Instance-proxy materials must be checked too: their bound paths are in the
    # instance namespace. Plain stage.Traverse() silently omits those materials.
    for prim in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies()):
        if not prim.IsA(UsdShade.Material):
            continue
        material = UsdShade.Material(prim)
        shader, _, _ = material.ComputeSurfaceSource()
        item = {
            "path": str(prim.GetPath()),
            "bound": str(prim.GetPath()) in bound_materials,
            "shader_id": "",
            "inputs": {},
            "issues": [],
            "shader_name": "",
        }
        if shader:
            item["shader_id"] = str(shader.GetIdAttr().Get() or "")
            item["shader_name"] = shader.GetPrim().GetName()
            for inp in shader.GetInputs():
                if inp.GetAttr().HasAuthoredValueOpinion() or inp.HasConnectedSource():
                    item["inputs"][str(inp.GetBaseName())] = {
                        "value": _value(inp.Get()),
                        "connected": bool(inp.HasConnectedSource()),
                    }
            if item["shader_id"] != "UsdPreviewSurface":
                item["issues"].append("Unsupported shader: " + item["shader_id"])
            allowed = {"diffuseColor", "roughness", "metallic"}
            for name, data in item["inputs"].items():
                if name == "opacity":
                    item["issues"].append(
                        "Explicit opacity: the legacy Maya USD Phong converter has a type error for this input."
                    )
                elif name not in allowed:
                    item["issues"].append("Material input has not been validated: " + name)
                elif name != "diffuseColor" and data["connected"]:
                    item["issues"].append("Connected parameter textures are not supported: " + name)
                elif name == "metallic" and data["value"] not in (None, 0, 0.0):
                    item["issues"].append(
                        "The legacy Phong import mode supports non-metal materials only."
                    )
            for child in Usd.PrimRange(prim, Usd.TraverseInstanceProxies()):
                if child.IsA(UsdShade.Shader):
                    node = UsdShade.Shader(child)
                    node_id = str(node.GetIdAttr().Get() or "")
                    if node_id not in {
                        "UsdPreviewSurface",
                        "UsdUVTexture",
                        "UsdPrimvarReader_float2",
                    }:
                        item["issues"].append("Unsupported network node: " + node_id)
        else:
            item["issues"].append(
                "No universal surface output was found. A dedicated rendering backend may be required."
            )
        report["materials"].append(item)
        if item["bound"]:
            report["native_errors"].extend(item["path"] + ": " + issue for issue in item["issues"])
    from .pbr import inspect as inspect_pbr

    plans, bindings, pbr_errors, pbr_warnings = inspect_pbr(stage, bound_materials)
    report.update(
        pbr_materials=plans, pbr_bindings=bindings, pbr_errors=geometry_errors + pbr_errors
    )
    report["pbr_warnings"] = pbr_warnings
    from ue_maya_bridge.usd_cameras import read_cameras

    report["cameras"], camera_issues, report["camera_count"] = read_cameras(stage)
    for issue in camera_issues:
        message = "Camera {}: {}".format(issue["prim"], issue["reason"])
        report["native_errors"].append(message)
        report["pbr_errors"].append(message)
        report["warnings"].append(
            message + "; Stage mode retains the USD camera without creating a native camera copy."
        )
    if not report["meshes"] and not report["camera_count"]:
        report["errors"].append(
            "No loaded Mesh or Camera was found. Empty scenes and files containing only curves or procedural geometry are not supported."
        )
    if report["meshes"] and not bound_materials:
        report["warnings"].append(
            "Geometry has no USD material binding. Native import will create a default gray material."
        )
    if report["face_subsets"]:
        report["warnings"].append(
            "Face material subsets detected. Check per-face assignments after import."
        )
    report["native_errors"] = list(dict.fromkeys(report["native_errors"]))
    from ue_maya_bridge.usd_package import inspect_package

    source = inspect_package(path, report["layers"])
    if source["status"] == "verified" and source["placement_count"] != report["meshes"]:
        source["status"] = "invalid"
        source["errors"].append(
            "Placement count in the source report differs from the USD mesh path count."
        )
    if source["status"] == "verified" and source.get("camera_count", 0) != report["camera_count"]:
        source["status"] = "invalid"
        source["errors"].append("Camera count in the source report differs from the USD.")
    if source["status"] == "verified":
        source_cameras = {item["prim"]: item for item in source.get("cameras", [])}
        for camera in report["cameras"]:
            authored = source_cameras.get(camera["prim"])
            if not authored:
                continue
            if any(
                abs(camera[key] - authored[key]) > max(1e-4, abs(authored[key]) * 1e-6)
                for key in (
                    "focal_length_mm",
                    "aperture_width_mm",
                    "aperture_height_mm",
                    "horizontal_offset_mm",
                    "vertical_offset_mm",
                )
            ):
                source["status"] = "invalid"
                source["errors"].append(
                    "Source camera parameters differ from the USD: " + camera["prim"]
                )
            camera.update(
                label=authored["label"],
                camera_type=authored["camera_type"],
                frame_hint=authored["frame_hint"],
                warnings=authored.get("warnings", []),
                focal_source=authored.get("focal_source", "unknown"),
            )
            report["warnings"].extend(authored.get("warnings", []))
    report["ue_source"] = source
    report["errors"].extend("UE delivery package: " + message for message in source["errors"])
    report["warnings"].extend(source["warnings"])
    report["errors"] = list(dict.fromkeys(report["errors"]))
    report["warnings"] = list(dict.fromkeys(report["warnings"]))
    return report


def _scene_nodes():
    from maya.api import OpenMaya as om

    iterator = om.MItDependencyNodes()
    while not iterator.isDone():
        obj = iterator.thisNode()
        fn = om.MFnDependencyNode(obj)
        if obj.hasFn(om.MFn.kDagNode):
            name = om.MFnDagNode(obj).fullPathName()
        else:
            name = ":" + fn.name().lstrip(":")
        yield name, fn.uuid().asString()
        iterator.next()


def _uuids():
    # Maya 2023 ls(uuid=True) with no explicit objects returns names, not UUIDs.
    return {uid for _, uid in _scene_nodes()}


def _created(before):
    return [(node, uid) for node, uid in _scene_nodes() if uid not in before]


@contextmanager
def _transaction(mode):
    import maya.cmds as cmds

    if (
        cmds.currentUnit(query=True, linear=True) != "cm"
        or cmds.upAxis(query=True, axis=True) != "y"
    ):
        raise ToolError(
            "The Maya scene must use centimeters and Y-up. The tool will not change the current scene settings automatically."
        )
    old_namespace = cmds.namespaceInfo(currentNamespace=True, absoluteName=True)
    old_selection = cmds.ls(selection=True, long=True) or []
    before = _uuids()
    namespace = "USDTool_" + uuid4().hex[:10]
    try:
        cmds.namespace(add=namespace, parent=":")
        cmds.namespace(setNamespace=":" + namespace)
        root = cmds.createNode("transform", name="USD_Import")
        data = {"namespace": namespace, "root": root, "before": before}
        yield data
    except Exception as exc:
        cmds.namespace(setNamespace=old_namespace)
        failures = []
        # Delete only UUIDs created by this operation. This also covers importer
        # nodes that a third-party importer puts outside the current namespace.
        new_nodes = _created(before)
        for _, uid in reversed(new_nodes):
            nodes = cmds.ls(uid, long=True) or []
            if nodes:
                try:
                    cmds.delete(nodes[0])
                except Exception as cleanup_error:
                    failures.append(str(cleanup_error))
        if cmds.namespace(exists=":" + namespace):
            try:
                cmds.namespace(removeNamespace=":" + namespace)
            except Exception as cleanup_error:
                failures.append(str(cleanup_error))
        if failures:
            raise ToolError(
                "Import failed. Some newly created nodes could not be removed: {}; original error: {}".format(
                    "; ".join(failures), exc
                )
            ) from exc
        raise
    finally:
        cmds.namespace(setNamespace=old_namespace)
        existing = [n for n in old_selection if cmds.objExists(n)]
        if existing:
            cmds.select(existing, replace=True)
        else:
            cmds.select(clear=True)


def _load_file_impl(
    filename,
    mode="phong",
    allow_missing_textures=False,
    flip_normal_y=False,
    texture_output_directory="",
    material_overrides=None,
):
    """Always inspect again so changed source files cannot bypass validation."""
    if mode not in {"phong", "pbr", "stage", "phong_preview"}:
        raise ToolError("Unknown import mode.")
    if type(flip_normal_y) is not bool:
        raise ToolError("The normal flip setting must be a boolean.")
    if not isinstance(texture_output_directory, str):
        raise ToolError("The extracted texture output directory must be a path string.")
    report = inspect_file(filename)
    problems = list(report["errors"])
    if mode == "phong":
        problems += report["native_errors"]
    elif mode in ("pbr", "phong_preview"):
        problems += report["pbr_errors"]
    using_manual = mode in ("pbr", "phong_preview") and bool(material_overrides)
    if report["missing_assets"] and not allow_missing_textures and not using_manual:
        problems.append(
            "Textures/assets are missing. Repair their paths or explicitly enable Allow missing textures/assets before importing."
        )
    if problems:
        raise ToolError("\n".join(problems[:15]))
    prepared_plans = []
    separated_textures = []
    if mode in ("pbr", "phong_preview"):
        from .texture_channels import prepare
        from .pbr import apply_overrides

        effective_plans = apply_overrides(report, material_overrides)
        if using_manual:
            missing = [
                v["texture"]["path"]
                for p in effective_plans
                for v in p["inputs"].values()
                if "texture" in v and not Path(v["texture"]["path"]).is_file()
            ]
            if missing:
                raise ToolError("Missing textures still require replacement: " + "\n".join(missing))
        prepared_plans, separated_textures = prepare(
            effective_plans, report["path"], texture_output_directory
        )
        if using_manual and report["missing_assets"]:
            report["warnings"].append(
                "The source USD contains missing assets. Materials were rebuilt using valid manual/original textures; the source file was not modified."
            )
    import maya.cmds as cmds

    with _transaction(mode) as op:
        root = op["root"]
        source = _maya_path(report["path"])
        warnings = list(report["warnings"])
        pbr_materials = []
        preview_materials = []
        pbr_textures = []
        native_compatibility = False
        if mode in ("pbr", "phong_preview"):
            warnings += report["pbr_warnings"]
        if mode == "phong_preview":
            warnings.append(
                "Phong is a preview approximation: Roughness maps to Cosine Power, and Metallic approximates diffuse/specular mixing. It is not equivalent to PBR rendering."
            )
        if mode == "stage":
            import mayaUsd.lib

            proxy = cmds.createNode("mayaUsdProxyShape", name="USD_StageShape", parent=root)
            cmds.setAttr(proxy + ".filePath", source, type="string")
            cmds.connectAttr("time1.outTime", proxy + ".time", force=True)
            stage = mayaUsd.lib.GetPrim(proxy).GetStage()
            if not stage or not stage.GetPseudoRoot().GetChildren():
                raise ToolError("Maya USD could not create a stage.")
        else:
            cmds.mayaUSDImport(
                file=source,
                parent=root,
                primPath="/",
                readAnimData=False,
                shadingMode=(
                    [("none", "")]
                    if mode in ("pbr", "phong_preview")
                    else [("useRegistry", "UsdPreviewSurface")]
                ),
                preferredMaterial="phong",
                importInstances=True,
            )
            meshes = cmds.ls(root, dag=True, type="mesh", long=True, allPaths=True) or []
            if not meshes and report["meshes"]:
                from .native_import import recover

                warnings.append(recover(report, op, mode))
                native_compatibility = True
                meshes = cmds.ls(root, dag=True, type="mesh", long=True, allPaths=True) or []
            if len(meshes) != report["meshes"]:
                raise ToolError(
                    "Native mesh placement count differs from the USD ({} / {}). This import was rolled back.".format(
                        len(meshes), report["meshes"]
                    )
                )
            # Assets without authored materials still get a useful Phong result.
            unassigned = []
            from maya.api import OpenMaya as om

            for mesh in meshes:
                selection = om.MSelectionList()
                selection.add(mesh)
                dag = selection.getDagPath(0)
                sets, _ = om.MFnMesh(dag).getConnectedShaders(dag.instanceNumber())
                groups = [om.MFnDependencyNode(node).name() for node in sets]
                if not groups or groups == ["initialShadingGroup"]:
                    unassigned.append(mesh)
            if mode in ("pbr", "phong_preview"):
                from .pbr import materialize as materialize_pbr

                built, pbr_textures = materialize_pbr(
                    report,
                    root,
                    op["namespace"],
                    flip_normal_y,
                    plans=prepared_plans,
                    **({"target": "phong"} if mode == "phong_preview" else {}),
                )
                if mode == "pbr":
                    pbr_materials = built
                else:
                    preview_materials = built
            elif unassigned:
                gray = cmds.shadingNode("phong", asShader=True, name="DefaultGray")
                sg = cmds.sets(
                    renderable=True, noSurfaceShader=True, empty=True, name="DefaultGraySG"
                )
                cmds.setAttr(gray + ".color", 0.5, 0.5, 0.5, type="double3")
                cmds.connectAttr(gray + ".outColor", sg + ".surfaceShader")
                for mesh in unassigned:
                    cmds.sets(mesh, edit=True, forceElement=sg)
                warnings.append(
                    "{} unbound meshes were assigned a default gray Phong material.".format(
                        len(unassigned)
                    )
                )
        from .cameras import materialize

        imported_cameras = materialize(report, root, op["namespace"], mode)
        for name, value in (("usdSourceFile", source), ("usdLoadMode", mode)):
            cmds.addAttr(root, longName=name, dataType="string")
            cmds.setAttr(root + "." + name, value, type="string")
        new = _created(op["before"])
        phongs = []
        textures = []
        for name, uid in new:
            node_type = cmds.nodeType(name)
            if node_type == "phong":
                details = next((m for m in preview_materials if m["uuid"] == uid), {})
                phongs.append(
                    dict(
                        details,
                        node=name,
                        uuid=uid,
                        color=cmds.getAttr(name + ".color")[0],
                        cosine_power=cmds.getAttr(name + ".cosinePower"),
                    )
                )
            elif node_type == "file":
                details = next((t for t in pbr_textures if t["uuid"] == uid), {})
                textures.append(
                    dict(
                        details,
                        node=name,
                        path=cmds.getAttr(name + ".fileTextureName"),
                        color_space=cmds.getAttr(name + ".colorSpace"),
                    )
                )
        native_meshes = (
            cmds.listRelatives(root, allDescendents=True, type="mesh", fullPath=True) or []
        )
        unique_mesh_ids = {cmds.ls(mesh, uuid=True)[0] for mesh in native_meshes}
        result = {
            "mode": mode,
            "source": Path(report["path"]).as_posix(),
            "maya_source": source,
            "root": (cmds.ls(root, long=True) or [root])[0],
            "root_uuid": cmds.ls(root, uuid=True)[0],
            "namespace": op["namespace"],
            "native_meshes": len(unique_mesh_ids),
            "phongs": phongs,
            "textures": textures,
            "materials": phongs + pbr_materials,
            "pbr_materials": pbr_materials,
            "flip_normal_y": flip_normal_y,
            "separated_textures": separated_textures,
            "material_overrides": material_overrides or {},
            "native_compatibility": native_compatibility,
            "native_mesh_paths": len(
                cmds.ls(root, dag=True, type="mesh", long=True, allPaths=True) or []
            ),
            "cameras": imported_cameras,
            "native_cameras": len(imported_cameras),
            "created_nodes": len(new),
            "warnings": list(dict.fromkeys(warnings)),
            "inspection": report,
        }
        if mode == "phong":
            bound = sum(1 for m in report["materials"] if m["bound"])
            if bound and not phongs:
                raise ToolError(
                    "The USD has material bindings, but no Phong material was created. Check material compatibility."
                )
        return result


def load_file(
    filename,
    mode="phong",
    allow_missing_textures=False,
    flip_normal_y=False,
    texture_output_directory="",
    material_overrides=None,
):
    """Execute through a Python MPxCommand for complete undo/redo.

    Maya USD 0.16's importer does not undo all generated shading nodes. The
    wrapper owns exactly the new dependency nodes and restores them on redo.
    """
    environment()
    import maya.cmds as cmds

    if not cmds.undoInfo(query=True, state=True):
        raise ToolError("Enable Undo in Maya before importing.")
    plugin = Path(__file__).with_name("usd_scene_tool_undo.py")
    plugin_path = _maya_path(plugin)
    if not cmds.pluginInfo(plugin_path, query=True, loaded=True):
        cmds.loadPlugin(plugin_path, quiet=True)
    request = json.dumps(
        {
            "filename": str(filename),
            "mode": mode,
            "allow_missing_textures": bool(allow_missing_textures),
            "flip_normal_y": flip_normal_y,
            "texture_output_directory": texture_output_directory,
            "material_overrides": material_overrides,
        }
    )
    try:
        raw = cmds.usdSceneToolLoad(request)
        if isinstance(raw, (list, tuple)) and len(raw) == 1:
            raw = raw[0]
        return json.loads(raw)
    except RuntimeError as exc:
        raise ToolError(str(exc)) from exc


def select_result(result, materials=False):
    import maya.cmds as cmds

    ids = (
        [p["uuid"] for p in result.get("materials", result.get("phongs", []))]
        if materials
        else [result["root_uuid"]]
    )
    nodes = []
    for uid in ids:
        nodes.extend(cmds.ls(uid, long=True) or [])
    if not nodes:
        raise ToolError(
            "The imported objects could not be found. They may have been undone or deleted."
        )
    cmds.select(nodes, replace=True)
    return nodes


def save_report(filename, data):
    Path(filename).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
