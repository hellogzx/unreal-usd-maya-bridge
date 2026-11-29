"""Small Qt5 UI, using only Maya's bundled PySide2."""

import json
from contextlib import contextmanager
from pathlib import Path

from PySide2 import QtCore, QtGui, QtWidgets

from . import __version__, core

_WINDOW = None
BASE = Path(__file__).resolve().parents[1]
SAMPLES = [
    ("Color and Bindings", "01_material_binding.usda"),
    ("Checker Texture", "02_texture_binding.usda"),
    ("Layer Overrides", "03_roughness_override.usda"),
    ("Separate PBR Maps", "05_pbr_separate_textures.usda"),
]


class Window(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("USDSceneMaterialTool")
        self.setWindowTitle("USD Scene and Material Tool | " + __version__)
        self.setWindowFlags(self.windowFlags() ^ QtCore.Qt.WindowContextHelpButtonHint)
        self.resize(960, 900)
        self.setMinimumSize(760, 700)
        self.setFont(QtGui.QFont("Segoe UI", 10))
        # Maya's application stylesheet otherwise overrides some font metrics
        # and form-layout sizing. Keep this dialog's controls consistent.
        self.setStyleSheet(
            """
            QLabel, QLineEdit, QPushButton, QGroupBox, QRadioButton, QCheckBox,
            QTabBar::tab, QHeaderView::section, QPlainTextEdit, QTableWidget {
                font-family: 'Segoe UI'; font-size: 13px;
            }
            QLabel, QGroupBox, QRadioButton, QCheckBox { color: #e4eaee; }
            QLineEdit, QPlainTextEdit, QTableWidget { background: #1d242b; color: #e4eaee; selection-background-color: #227e73; }
            QPushButton { background: #3c4752; color: #e4eaee; padding: 6px 10px; }
            QPushButton:disabled { color: #85909a; background: #303942; }
            QTabBar::tab, QHeaderView::section { background: #303942; color: #e4eaee; padding: 6px; }
            QTabBar::tab:selected { background: #227e73; color: white; }
        """
        )
        palette = self.palette()
        for role, color in (
            (QtGui.QPalette.Window, "#272e36"),
            (QtGui.QPalette.WindowText, "#e4eaee"),
            (QtGui.QPalette.Base, "#1d242b"),
            (QtGui.QPalette.AlternateBase, "#303942"),
            (QtGui.QPalette.Text, "#e4eaee"),
            (QtGui.QPalette.Button, "#3c4752"),
            (QtGui.QPalette.ButtonText, "#e4eaee"),
            (QtGui.QPalette.Highlight, "#227e73"),
            (QtGui.QPalette.HighlightedText, "#ffffff"),
        ):
            palette.setColor(role, QtGui.QColor(color))
        self.setPalette(palette)
        self.setAutoFillBackground(True)
        self.inspection = None
        self.result = None
        self.loaded_cameras = []
        self._busy = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        title = QtWidgets.QLabel("USD Scenes and Materials")
        title.setStyleSheet("font-size: 22px; font-weight: 600; color: #7cddce;")
        layout.addWidget(title)
        self.env_label = QtWidgets.QLabel(
            "Maya 2023 / 2024 | Maya USD loads automatically when checking or importing"
        )
        self.env_label.setStyleSheet("color: #b9c2c9;")
        layout.addWidget(self.env_label)

        file_row = QtWidgets.QHBoxLayout()
        self.path = QtWidgets.QLineEdit()
        self.path.setObjectName("usdFilePath")
        self.path.setPlaceholderText("Select a .usd / .usda / .usdc scene file")
        self.path.setMinimumHeight(34)
        self.browse_button = QtWidgets.QPushButton("Browse...")
        self.browse_button.clicked.connect(self.browse)
        file_row.addWidget(self.path, 1)
        file_row.addWidget(self.browse_button)
        layout.addLayout(file_row)
        self.path.textChanged.connect(self.path_changed)

        mode_box = QtWidgets.QGroupBox("Import Mode")
        modes = QtWidgets.QVBoxLayout(mode_box)
        self.phong = QtWidgets.QRadioButton(
            "Maya Geometry / Cameras + Phong | Editable native nodes"
        )
        self.phong.setObjectName("phongMode")
        self.pbr = QtWidgets.QRadioButton(
            "Maya Geometry / Cameras + Standard Surface (PBR) | Extract separate channel maps"
        )
        self.pbr.setObjectName("pbrMode")
        self.stage = QtWidgets.QRadioButton(
            "Keep USD Stage | Add native static camera copies for viewport switching"
        )
        self.stage.setObjectName("stageMode")
        self.phong.setChecked(True)
        modes.addWidget(self.phong)
        modes.addWidget(self.pbr)
        modes.addWidget(self.stage)
        self.flip_normal_y = QtWidgets.QCheckBox(
            "Flip PBR Normal Green Channel (for DirectX maps when needed)"
        )
        self.flip_normal_y.setObjectName("flipNormalY")
        self.flip_normal_y.setToolTip(
            "Apply an additional Y flip after the normal decoding recorded in USD. Affects this PBR import only."
        )
        modes.addWidget(self.flip_normal_y)
        for radio in (self.phong, self.pbr, self.stage):
            radio.toggled.connect(self.mode_changed)
        self.allow_missing = QtWidgets.QCheckBox(
            "Allow missing textures/assets (appearance may use placeholders)"
        )
        self.allow_missing.setObjectName("allowMissingTextures")
        modes.addWidget(self.allow_missing)
        texture_row = QtWidgets.QHBoxLayout()
        texture_row.addWidget(QtWidgets.QLabel("Texture Folder:"))
        self.texture_directory = QtWidgets.QLineEdit()
        self.texture_directory.setObjectName("textureOutputDirectory")
        self.texture_directory.setPlaceholderText("Blank: Maya_PBR_Textures beside the USD")
        self.texture_directory.setToolTip(
            "Roughness and Metallic become separate grayscale PNGs. Normal stays RGB. Undo retains generated files."
        )
        self.texture_directory_button = QtWidgets.QPushButton("Browse Folder...")
        self.texture_directory_button.clicked.connect(self.browse_texture_directory)
        texture_row.addWidget(self.texture_directory, 1)
        texture_row.addWidget(self.texture_directory_button)
        modes.addLayout(texture_row)
        layout.addWidget(mode_box)

        action_row = QtWidgets.QHBoxLayout()
        self.check_button = QtWidgets.QPushButton("Check File")
        self.check_button.setObjectName("inspectButton")
        self.check_button.clicked.connect(self.check)
        self.load_button = QtWidgets.QPushButton("Import into Current Scene")
        self.load_button.setObjectName("loadButton")
        self.load_button.setMinimumHeight(38)
        self.load_button.setStyleSheet(
            "QPushButton { background: #227e73; color: white; font-weight: 600; padding: 8px 18px; } QPushButton:disabled { background: #555; }"
        )
        self.load_button.clicked.connect(self.load)
        action_row.addWidget(self.check_button)
        action_row.addWidget(self.load_button, 1)
        layout.addLayout(action_row)
        self.status = QtWidgets.QLabel("Ready | USD and Maya scenes must use centimeters and Y-up")
        self.status.setWordWrap(True)
        self.status.setObjectName("statusLabel")
        layout.addWidget(self.status)

        self.tabs = QtWidgets.QTabWidget()
        overview = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(overview)
        form.setSpacing(10)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self.summary_labels = {}
        for key, label in [
            ("units", "Units / Up Axis"),
            ("meshes", "Meshes / Instances"),
            ("materials", "Materials / Face Subsets"),
            ("layers", "Layers / Missing Assets"),
            ("loaded", "Last Import"),
        ]:
            value = QtWidgets.QLabel("—")
            value.setWordWrap(True)
            value.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
            value.setMinimumHeight(24)
            value.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            self.summary_labels[key] = value
            form.addRow(label + ": ", value)
        self.tabs.addTab(overview, "Overview")
        self.materials = QtWidgets.QTableWidget(0, 5)
        self.materials.setHorizontalHeaderLabels(
            ["USD Material Path", "Shader Type", "roughness", "Phong Check", "PBR Check"]
        )
        self.materials.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.materials.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.materials.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.materials.setColumnWidth(1, 150)
        self.materials.setColumnWidth(2, 80)
        self.materials.setColumnWidth(3, 100)
        self.materials.setColumnWidth(4, 100)
        self.materials.verticalHeader().hide()
        self.tabs.addTab(self.materials, "USD Materials")
        self.source = QtWidgets.QPlainTextEdit()
        self.source.setObjectName("ueSourceReport")
        self.source.setReadOnly(True)
        self.source.setPlaceholderText(
            "Select scene.usda from a UE export package to view its source records and skipped items."
        )
        self.tabs.addTab(self.source, "UE Source")
        camera_tab = QtWidgets.QWidget()
        camera_layout = QtWidgets.QVBoxLayout(camera_tab)
        camera_layout.addWidget(
            QtWidgets.QLabel("Last imported Maya cameras | Values below are import snapshots")
        )
        self.camera_table = QtWidgets.QTableWidget(0, 5)
        self.camera_table.setObjectName("cameraTable")
        self.camera_table.setHorizontalHeaderLabels(
            [
                "Name",
                "Source Type",
                "Focal Length (mm)",
                "Effective Aperture (mm)",
                "Suggested Output",
            ]
        )
        self.camera_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.camera_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.camera_table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.camera_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.camera_table.verticalHeader().hide()
        for column, width in ((1, 110), (2, 105), (3, 150), (4, 120)):
            self.camera_table.setColumnWidth(column, width)
        self.camera_table.itemSelectionChanged.connect(self.camera_selection_changed)
        camera_layout.addWidget(self.camera_table, 1)
        self.camera_info = QtWidgets.QLabel(
            "Import a USD with cameras to select cameras and switch the viewport here."
        )
        self.camera_info.setWordWrap(True)
        camera_layout.addWidget(self.camera_info)
        camera_tools = QtWidgets.QHBoxLayout()
        self.camera_select = QtWidgets.QPushButton("Select Camera")
        self.camera_view = QtWidgets.QPushButton("View Camera")
        self.camera_frame = QtWidgets.QPushButton("Match Source Frame")
        self.camera_select.clicked.connect(lambda: self.camera_action("select"))
        self.camera_view.clicked.connect(lambda: self.camera_action("view"))
        self.camera_frame.clicked.connect(lambda: self.camera_action("frame"))
        for button in (self.camera_select, self.camera_view, self.camera_frame):
            camera_tools.addWidget(button)
        camera_layout.addLayout(camera_tools)
        note = QtWidgets.QLabel(
            "Match Source Frame changes global output dimensions and pixel aspect. It supports Undo. View Camera does not change render camera selection."
        )
        note.setWordWrap(True)
        camera_layout.addWidget(note)
        self.tabs.addTab(camera_tab, "Cameras")
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setObjectName("resultLog")
        self.log.setPlaceholderText(
            "Inspection results, missing paths, generated materials and error details appear here."
        )
        self.tabs.addTab(self.log, "Results and Details")
        layout.addWidget(self.tabs, 1)

        tools = QtWidgets.QHBoxLayout()
        self.select_button = QtWidgets.QPushButton("Select Imported Objects")
        self.select_button.clicked.connect(lambda: self.select(False))
        self.material_button = QtWidgets.QPushButton("Select Materials")
        self.material_button.clicked.connect(lambda: self.select(True))
        self.hypershade_button = QtWidgets.QPushButton("Open Hypershade")
        self.hypershade_button.clicked.connect(self.hypershade)
        self.report_button = QtWidgets.QPushButton("Save Report...")
        self.report_button.clicked.connect(self.export_report)
        for button in (
            self.select_button,
            self.material_button,
            self.hypershade_button,
            self.report_button,
        ):
            tools.addWidget(button)
        layout.addLayout(tools)

        samples = QtWidgets.QHBoxLayout()
        samples.addWidget(QtWidgets.QLabel("Samples:"))
        self.sample_buttons = []
        for i, (label, _) in enumerate(SAMPLES):
            button = QtWidgets.QPushButton("{} · {}".format(i + 1, label))
            button.setObjectName("sampleButton" + str(i + 1))
            button.clicked.connect(lambda checked=False, index=i: self.choose_sample(index))
            samples.addWidget(button)
            self.sample_buttons.append(button)
        layout.addLayout(samples)
        footer = QtWidgets.QLabel(
            "Import adds to the current scene. Use Maya Undo (Ctrl+Z) to revert. Native imports do not follow external USD updates automatically."
        )
        footer.setWordWrap(True)
        footer.setStyleSheet("color: #b9c2c9; font-size: 11px;")
        layout.addWidget(footer)
        self.update_buttons()

    def update_buttons(self):
        has_path = bool(self.path.text().strip())
        for button in (self.check_button, self.load_button):
            button.setEnabled(has_path and not self._busy)
        self.select_button.setEnabled(bool(self.result) and not self._busy)
        self.material_button.setEnabled(
            bool(self.result and self.result.get("materials", self.result.get("phongs")))
            and not self._busy
        )
        for radio in (self.phong, self.pbr, self.stage):
            radio.setEnabled(not self._busy)
        self.flip_normal_y.setEnabled(self.pbr.isChecked() and not self._busy)
        self.texture_directory.setEnabled(self.pbr.isChecked() and not self._busy)
        self.texture_directory_button.setEnabled(self.pbr.isChecked() and not self._busy)
        self.report_button.setEnabled(bool(self.inspection or self.result) and not self._busy)
        has_camera = bool(self.loaded_cameras and self.camera_table.currentRow() >= 0)
        for button in (self.camera_select, self.camera_view, self.camera_frame):
            button.setEnabled(has_camera and not self._busy)

    def mode_changed(self):
        if not hasattr(self, "load_button"):
            return
        self.update_buttons()
        if self.inspection:
            label = (
                "PBR"
                if self.pbr.isChecked()
                else ("Phong" if self.phong.isChecked() else "USD Stage")
            )
            self.status.setText(
                "Selected "
                + label
                + ". Material compatibility will be checked again before import."
            )

    def camera_selection_changed(self):
        row = self.camera_table.currentRow()
        if 0 <= row < len(self.loaded_cameras):
            record = self.loaded_cameras[row]
            hint = record["frame_hint"]
            self.camera_info.setText(
                "{} | Target aspect {:.6g}:1 | Matched output {} x {}, square pixels.\n{}".format(
                    record["label"],
                    record["aspect_ratio"],
                    hint["width"],
                    hint["height"],
                    record["prim"],
                )
            )
        self.update_buttons()

    def display_cameras(self, records):
        self.loaded_cameras = records
        self.camera_table.setRowCount(0)
        self.camera_table.setRowCount(len(records))
        for row, record in enumerate(records):
            kind = {
                "CineCameraComponent": "CineCamera",
                "CameraComponent": "Standard Camera",
                "UsdCamera": "USD Camera",
            }.get(record["camera_type"], record["camera_type"])
            hint = record["frame_hint"]
            values = (
                record["label"],
                kind,
                "{:.6g}".format(record["focal_length_mm"]),
                "{:.6g} × {:.6g}".format(record["aperture_width_mm"], record["aperture_height_mm"]),
                "{} × {}".format(hint["width"], hint["height"]),
            )
            for column, value in enumerate(values):
                cell = QtWidgets.QTableWidgetItem(value)
                cell.setToolTip(value)
                self.camera_table.setItem(row, column, cell)
        if records:
            self.camera_table.selectRow(0)
        else:
            self.camera_info.setText(
                "The last import contains no static cameras available for viewport switching."
            )
        self.update_buttons()

    def camera_action(self, operation):
        row = self.camera_table.currentRow()
        if not 0 <= row < len(self.loaded_cameras):
            return
        try:
            from . import cameras

            record = self.loaded_cameras[row]
            if operation == "select":
                cameras.select_camera(record)
                self.status.setText("Selected camera: " + record["label"])
            elif operation == "view":
                cameras.view_camera(record)
                self.status.setText(
                    "Camera view changed. Match the source frame when consistent composition is required."
                )
            else:
                hint = cameras.match_frame(record)
                self.status.setText(
                    "Source frame matched: {} x {}, pixel aspect 1. Undo is supported.".format(
                        hint["width"], hint["height"]
                    )
                )
        except Exception as exc:
            self.error(exc)

    def path_changed(self):
        self.inspection = None
        self.source.clear()
        self.materials.setRowCount(0)
        for key in ("units", "meshes", "materials", "layers"):
            self.summary_labels[key].setText("—")
        self.status.setText("File changed. Check it before importing.")
        self.update_buttons()

    @contextmanager
    def working(self, message):
        if self._busy:
            raise core.ToolError("An operation is in progress. Wait for it to finish.")
        self._busy = True
        self.status.setText(message)
        self.update_buttons()
        self.browse_button.setEnabled(False)
        self.path.setEnabled(False)
        for button in self.sample_buttons:
            button.setEnabled(False)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents)
        try:
            yield
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self._busy = False
            self.browse_button.setEnabled(True)
            self.path.setEnabled(True)
            for button in self.sample_buttons:
                button.setEnabled(True)
            self.update_buttons()

    def error(self, exc):
        self.status.setText("Not completed: " + str(exc).splitlines()[0])
        self.log.appendPlainText("\n[Not completed]\n" + str(exc))
        self.tabs.setCurrentWidget(self.log)

    def browse(self):
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Select USD Scene", self.path.text(), "USD Scenes (*.usd *.usda *.usdc)"
        )
        if filename:
            self.path.setText(filename)
            self.check()

    def choose_sample(self, index):
        if SAMPLES[index][1] in ("04_pbr_textures.usda", "05_pbr_separate_textures.usda"):
            self.pbr.setChecked(True)
        self.path.setText(str(BASE / "usd_learning" / SAMPLES[index][1]))
        self.check()

    def display_inspection(self, report):
        self.inspection = report
        source = report.get("ue_source", {})
        if source.get("status") == "verified":
            mode = source.get("scope", {}).get("mode", "explicit")
            mode_label = {
                "selection": "Selected objects",
                "loaded": "Currently loaded scene",
                "explicit": "Explicit object list",
            }.get(mode, mode)
            lines = [
                "[Verified] USD file checksums match the UE source report.",
                "Engine: " + source["engine_version"],
                "UTC time: " + source["created_utc"],
                "Scope: " + mode_label,
                "Exported {} actors / {} components / {} placements / {} instances / {} assets / {} skipped items".format(
                    source["actor_count"],
                    source.get("component_count", 0),
                    source.get("placement_count", source["actor_count"]),
                    source.get("instance_count", 0),
                    source["asset_count"],
                    source["skipped_count"],
                ),
                "Geometry source: " + source["geometry_source"],
                "Report: " + source["manifest"],
            ]
            options = source.get("options")
            if options:
                lines += [
                    "[Geometry Settings] Requested LOD{} | {} | Missing LOD: {}".format(
                        options["lod_index"],
                        options["asset_format"].upper(),
                        "Fall back to LOD0" if options["missing_lod"] == "lod0" else "Skip",
                    )
                ]
                metrics = source["metrics"]
                lines += [
                    "[Export Statistics] USD {:.2f} MB / {:.2f} seconds (excludes report writing)".format(
                        metrics["usd_bytes"] / 1048576, metrics["usd_export_seconds"]
                    )
                ]
            stats = source.get("statistics", {})
            if "unique_triangles" in stats:
                lines += [
                    "[Triangles] Unique assets {:,} / All placements equivalent {:,}".format(
                        stats["unique_triangles"], stats["placed_triangles"]
                    )
                ]
            lines += ["\n[Note] " + s for s in source["warnings"]]
            lines += [
                "\n[Camera] {} | {:.6g} mm | Effective aperture {:.6g} x {:.6g} mm\n{}".format(
                    c["label"],
                    c["focal_length_mm"],
                    c["aperture_width_mm"],
                    c["aperture_height_mm"],
                    c["prim"],
                )
                for c in source.get("cameras", [])
            ]
            if options:
                from ue_maya_bridge.usd_options import choice_label

                lines += [
                    "\n[Asset Geometry] {}\n{} | {:,} triangles".format(
                        key, choice_label(item["geometry_choice"]), item["triangles"]
                    )
                    for key, item in stats["assets"].items()
                ]
            lines += [
                "\n[Skipped] {}\n{}\n{}".format(
                    item.get("label", ""), item.get("actor", ""), "; ".join(item["reasons"])
                )
                for item in source["skipped"]
            ]
            lines += [
                "\n[Placement] {}\n{}\n{} | Instance {} -> {}".format(
                    item["label"],
                    item["actor"],
                    item.get("component", "No component record in this legacy report"),
                    item.get("instance_index"),
                    item["prim"],
                )
                for item in source["placements"][:1000]
            ]
            if len(source["placements"]) > 1000:
                lines += [
                    "\nShowing the first 1,000 placements only. Save the report for complete records."
                ]
            self.source.setPlainText("\n".join(lines))
        elif source.get("status") == "invalid":
            self.source.setPlainText(
                "[UE source report validation failed]\n" + "\n".join(source.get("errors", []))
            )
        else:
            self.source.setPlainText(
                "No UE source report. This file can still be checked and imported as a regular USD."
            )
        self.env_label.setText(
            "Maya {}  ·  Maya USD {}  ·  USD SDK {}".format(
                report["maya"], report["maya_usd"], ".".join(map(str, report["usd_sdk"]))
            )
        )
        values = {
            "units": "{} meters/unit | {}-up".format(report["meters_per_unit"], report["up_axis"]),
            "meshes": "{} mesh paths / {} instance roots / {} cameras".format(
                report["meshes"], report["instances"], report["camera_count"]
            ),
            "materials": "{} materials / {} face subsets".format(
                len(report["materials"]), report["face_subsets"]
            ),
            "layers": "{} layers / {} missing assets".format(
                len(report["layers"]), len(report["missing_assets"])
            ),
        }
        for key, value in values.items():
            self.summary_labels[key].setText(value)
        self.materials.setRowCount(len(report["materials"]))
        for row, material in enumerate(report["materials"]):
            roughness = material["inputs"].get("roughness", {})
            rough_text = (
                "Connected"
                if roughness.get("connected")
                else str(roughness.get("value", "Default"))
            )
            if isinstance(roughness.get("value"), float):
                rough_text = "{:.4g}".format(roughness["value"])
            status = (
                "Unbound"
                if not material["bound"]
                else ("Needs Attention" if material["issues"] else "Convertible")
            )
            pbr_issues = [
                e for e in report.get("pbr_errors", []) if e.startswith(material["path"] + ": ")
            ]
            pbr_status = (
                "Unbound"
                if not material["bound"]
                else ("Needs Attention" if pbr_issues else "Convertible")
            )
            for col, value in enumerate(
                (
                    material["path"],
                    material["shader_id"] or "No universal output",
                    rough_text,
                    status,
                    pbr_status,
                )
            ):
                item = QtWidgets.QTableWidgetItem(value)
                item.setToolTip("\n".join(pbr_issues if col == 4 else material["issues"]) or value)
                self.materials.setItem(row, col, item)
        lines = ["[File] " + report["path"]]
        lines += ["[Import Blocked] " + s for s in report["errors"]]
        lines += ["[Phong Limitation] " + s for s in report["native_errors"]]
        lines += ["[PBR Limitation] " + s for s in report.get("pbr_errors", [])]
        lines += ["[PBR Note] " + s for s in report.get("pbr_warnings", [])]
        lines += ["[Note] " + s for s in report["warnings"]]
        lines += ["[Missing Asset] " + s for s in report["missing_assets"]]
        lines += ["[Dependency Layer] " + s for s in report["layers"]]
        self.log.setPlainText("\n".join(lines))

    def check(self):
        try:
            with self.working("Checking file, dependencies and materials..."):
                report = core.inspect_file(self.path.text().strip())
                self.display_inspection(report)
                if report["errors"]:
                    self.status.setText(
                        "Check complete | Import-blocking issues found. See details."
                    )
                    self.tabs.setCurrentWidget(self.log)
                elif self.pbr.isChecked() and report.get("pbr_errors"):
                    self.status.setText(
                        "Check complete | PBR conversion has limitations. See details."
                    )
                elif self.phong.isChecked() and report["native_errors"]:
                    self.status.setText(
                        "Check complete | Phong conversion has limitations. Review PBR or Stage mode."
                    )
                else:
                    self.status.setText(
                        "Check complete | {} meshes, {} materials.".format(
                            report["meshes"], len(report["materials"])
                        )
                    )
        except Exception as exc:
            self.error(exc)

    def load(self):
        try:
            with self.working(
                "Loading plugins and scene. Review any first-time security prompt in Maya..."
            ):
                mode = (
                    "stage"
                    if self.stage.isChecked()
                    else ("pbr" if self.pbr.isChecked() else "phong")
                )
                result = core.load_file(
                    self.path.text().strip(),
                    mode,
                    self.allow_missing.isChecked(),
                    self.flip_normal_y.isChecked() if mode == "pbr" else False,
                    self.texture_directory.text().strip() if mode == "pbr" else "",
                )
                self.result = result
                self.display_inspection(result["inspection"])
                self.display_cameras(result.get("cameras", []))
                self.summary_labels["loaded"].setText(result["root"])
                self.log.appendPlainText("\n[Imported] " + result["root"])
                for material in result["phongs"]:
                    self.log.appendPlainText(
                        "[Phong] {} · cosinePower={:.6g}".format(
                            material["node"], material["cosine_power"]
                        )
                    )
                for material in result.get("pbr_materials", []):
                    self.log.appendPlainText(
                        "[PBR Standard Surface] {}\n{}".format(
                            material["node"], material["usd_material"] or "Default gray"
                        )
                    )
                for texture in result["textures"]:
                    self.log.appendPlainText(
                        "[Texture {}] {} | {}\n{}".format(
                            texture.get("usage", ""),
                            texture["node"],
                            texture["color_space"],
                            texture["path"],
                        )
                    )
                for record in result.get("separated_textures", []):
                    self.log.appendPlainText(
                        "[Separate {}] {} channel -> {}\n{}".format(
                            record["usage"],
                            record["source_channel"].upper(),
                            record["path"],
                            (
                                "Reused verified file"
                                if record["reused"]
                                else "{}-bit grayscale PNG".format(record["bits"])
                            ),
                        )
                    )
                if result.get("separated_textures"):
                    self.log.appendPlainText(
                        "[Note] Undo removes scene nodes only. Generated textures are retained for Redo and saved scenes."
                    )
                for warning in result["warnings"]:
                    self.log.appendPlainText("[Note] " + warning)
                if mode == "stage":
                    self.status.setText(
                        "USD stage imported | {} meshes / {} static camera copies".format(
                            result["inspection"]["meshes"], result["native_cameras"]
                        )
                    )
                else:
                    self.status.setText(
                        "Import complete{} | {} mesh placements / {} shapes / {} {} / {} cameras".format(
                            " (with notes)" if result["warnings"] else "",
                            result.get("native_mesh_paths", result["native_meshes"]),
                            result["native_meshes"],
                            len(result.get("materials", result["phongs"])),
                            "PBR materials" if mode == "pbr" else "Phong",
                            result["native_cameras"],
                        )
                    )
                self.tabs.setCurrentWidget(self.log)
        except Exception as exc:
            self.error(exc)

    def select(self, materials):
        try:
            if self.result:
                core.select_result(self.result, materials)
        except Exception as exc:
            self.error(exc)

    def browse_texture_directory(self):
        directory = QtWidgets.QFileDialog.getExistingDirectory(
            self,
            "Select Extracted Texture Output Folder",
            self.texture_directory.text() or str(Path(self.path.text()).parent),
        )
        if directory:
            self.texture_directory.setText(directory)

    def hypershade(self):
        try:
            import maya.mel as mel

            mel.eval("HypershadeWindow;")
        except Exception as exc:
            self.error(exc)

    def export_report(self):
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save Inspection Report", "usd_report.json", "JSON Reports (*.json)"
        )
        if filename:
            try:
                core.save_report(
                    filename, {"inspection": self.inspection, "last_import": self.result}
                )
                self.status.setText("Report saved: " + filename)
            except Exception as exc:
                self.error(exc)


def show():
    global _WINDOW
    if _WINDOW is not None:
        try:
            _WINDOW.show()
            _WINDOW.raise_()
            _WINDOW.activateWindow()
            return _WINDOW
        except RuntimeError:
            _WINDOW = None
    from maya import OpenMayaUI
    from shiboken2 import wrapInstance

    pointer = OpenMayaUI.MQtUtil.mainWindow()
    parent = wrapInstance(int(pointer), QtWidgets.QWidget) if pointer else None
    _WINDOW = Window(parent)
    _WINDOW.show()
    return _WINDOW
