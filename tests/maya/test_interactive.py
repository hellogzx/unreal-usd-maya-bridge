"""Additive English-edition acceptance in an already initialized Maya session.

Run runpy.run_path(path)["run"]() from Maya's Python Script Editor. This test
does not open/save/reset the working scene or change its units/security settings.
"""

import hashlib
import json
import os
import re
import sys
import traceback
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(os.environ.get("USD_BRIDGE_TEST_OUTPUT", ROOT / ".test-results/english2024"))


def run():
    import maya.cmds as cmds
    from PySide2 import QtWidgets
    from usd_scene_tool import __version__, core, show, simple_pbr, ui

    assert Path(core.__file__).resolve().parents[1] == ROOT
    assert cmds.about(version=True).startswith("2024"), "Run this acceptance in Maya 2024."
    assert cmds.undoInfo(query=True, state=True), "Undo must already be enabled."
    OUTPUT.mkdir(parents=True, exist_ok=True)
    baseline = core._uuids()
    selection = cmds.ls(selection=True, long=True) or []
    modified = cmds.file(query=True, modified=True)
    scene = cmds.file(query=True, sceneName=True)
    source = ROOT / "usd_learning/05_pbr_separate_textures.usda"
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    result = {
        "passed": False,
        "version": __version__,
        "environment": core.environment(),
        "test_mode": "existing Maya 2024 interactive session; additive imports only",
        "checks": {},
    }
    window = show()
    advanced = None
    import_active = False

    def english_widgets(dialog):
        values = [dialog.windowTitle()]
        for widget in dialog.findChildren(QtWidgets.QWidget):
            for name in ("text", "placeholderText", "toolTip", "toPlainText"):
                method = getattr(widget, name, None)
                if callable(method):
                    value = method()
                    if isinstance(value, str):
                        values.append(value)
            if isinstance(widget, QtWidgets.QComboBox):
                values.extend(widget.itemText(i) for i in range(widget.count()))
            if isinstance(widget, QtWidgets.QTabWidget):
                values.extend(widget.tabText(i) for i in range(widget.count()))
        assert not any(re.search(r"[\u3400-\u9fff]", value) for value in values), values

    try:
        assert window.browse_button.text() == "Browse USD..."
        assert window.sample_button.text() == "PBR Sample"
        assert window.advanced_button.text() == "Advanced Tools"
        assert __version__ in window.windowTitle()
        with patch.object(
            QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(source), "")
        ) as picker:
            window.browse_button.click()
        assert picker.call_args[0][1] == "Select USD"
        assert window.inspection
        window.more.click()
        assert window.options.isVisible() and window.more.text() == "Fewer Options"
        window.more.click()
        for mode, expected in (("pbr", "standardSurface"), ("phong_preview", "phong")):
            window.material_mode.setCurrentIndex(window.material_mode.findData(mode))
            english_widgets(window)
            window.import_button.click()
            loaded = window.result
            assert loaded and loaded["mode"] == mode, window.details.toPlainText()
            import_active = True
            assert loaded["native_mesh_paths"] == 2 and len(loaded["materials"]) == 2
            assert len(loaded["textures"]) == 8
            for material in loaded["materials"]:
                node = material["node"]
                maps = material["channel_textures"]
                assert cmds.nodeType(node) == expected
                assert set(maps) == {"diffuseColor", "metallic", "roughness", "normal"}
                assert len({record["node"] for record in maps.values()}) == 4
                for role, record in maps.items():
                    assert Path(cmds.getAttr(record["node"] + ".fileTextureName")).is_file()
                    assert cmds.getAttr(record["node"] + ".colorSpace") == (
                        "sRGB" if role == "diffuseColor" else "Raw"
                    )
                assert cmds.listConnections(node + ".normalCamera", source=True, destination=False)
            assert window.status.text().startswith("Done |")
            english_widgets(window)
            cmds.undo()
            import_active = False
            assert core._uuids() == baseline
            cmds.redo()
            import_active = True
            assert all(cmds.ls(item["uuid"]) for item in loaded["materials"])
            cmds.undo()
            import_active = False
            assert core._uuids() == baseline
            result["checks"][mode + "_four_maps_english_feedback_undo_redo"] = True
            # Produce portable English screenshots, without machine-specific paths.
            if not os.environ.get("USD_BRIDGE_NO_SCREENSHOTS"):
                window.path.blockSignals(True)
                original = window.path.text()
                window.path.setText("usd_learning/05_pbr_separate_textures.usda")
                QtWidgets.QApplication.processEvents()
                destination = (
                    ROOT
                    / "docs/images"
                    / ("simple-pbr.png" if mode == "pbr" else "phong-preview.png")
                )
                assert window.grab().save(str(destination))
                window.path.setText(original)
                window.path.blockSignals(False)

        window.material_mode.setCurrentIndex(window.material_mode.findData("pbr"))
        window.target.setCurrentIndex(1)
        target = window.target.currentData()
        for role, name in (
            ("diffuseColor", "basecolor"),
            ("metallic", "metallic"),
            ("roughness", "roughness"),
            ("normal", "normal"),
        ):
            window.channel_fields[role].setText(
                str(ROOT / ("usd_learning/textures/pbr_" + name + ".png"))
            )
        window.import_button.click()
        assert window.result and set(window.result["material_overrides"]) == {target}
        import_active = True
        cmds.undo()
        import_active = False
        assert core._uuids() == baseline
        result["checks"]["four_manual_maps"] = True

        window.channel_fields["normal"].setText(str(OUTPUT / "missing_normal.png"))
        window.import_button.click()
        assert "Missing" in window.details.toPlainText(), window.details.toPlainText()
        assert window.status.text().startswith("Not completed:")
        assert core._uuids() == baseline
        english_widgets(window)
        result["checks"]["english_missing_texture_error_preserves_scene"] = True
        # Clear test overrides before leaving the tool for the artist.
        for field in window.channel_fields.values():
            field.clear()
        window.path.setText(str(OUTPUT / "missing_scene.usda"))
        assert not window.inspect()
        assert "USD file not found:" in window.details.toPlainText()
        english_widgets(window)
        window.path.setText(str(source))
        assert window.inspect()

        window.advanced_button.click()
        advanced = ui._WINDOW
        assert advanced and advanced.isVisible()
        advanced.path.setText(str(source))
        advanced.pbr.setChecked(True)
        advanced.check_button.click()
        assert advanced.inspection, advanced.log.toPlainText()
        english_widgets(advanced)
        for index in range(advanced.tabs.count()):
            advanced.tabs.setCurrentIndex(index)
            QtWidgets.QApplication.processEvents()
        result["checks"]["advanced_panel_tabs_and_inspection_in_english"] = True
        advanced.close()
        window.details_button.setChecked(False)
        window.result = None
        window.update_buttons()
        window.raise_()
        assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        assert core._uuids() == baseline
        assert cmds.file(query=True, sceneName=True) == scene
        result["checks"]["original_scene_and_source_preserved"] = True
        result["checks"]["english_dialogs_options_and_placeholders"] = True
        plugin = core._maya_path(Path(core.__file__).with_name("usd_scene_tool_undo.py"))
        result["undo_plugin_version"] = cmds.pluginInfo(plugin, query=True, version=True)
        result["passed"] = True
    except Exception:
        result["error"] = traceback.format_exc()
        if import_active:
            cmds.undo()
    finally:
        enabled = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(stateWithoutFlush=False)
        try:
            cmds.select(selection, replace=True) if selection else cmds.select(clear=True)
        finally:
            cmds.undoInfo(stateWithoutFlush=enabled)
        if core._uuids() == baseline:
            cmds.file(modified=modified)
        result["source_sha256"] = {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for folder in ("usd_scene_tool", "ue_maya_bridge")
            for path in (ROOT / folder).glob("*.py")
        }
        (OUTPUT / "interactive.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
