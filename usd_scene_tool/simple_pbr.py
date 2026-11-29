"""Small USD importer with Standard Surface and preview Phong targets."""

from pathlib import Path
from PySide2 import QtCore, QtGui, QtWidgets
from . import __version__, core

_WINDOW = None
BASE = Path(__file__).resolve().parents[1]
CHANNELS = (
    ("diffuseColor", "Base Color"),
    ("metallic", "Metallic"),
    ("roughness", "Roughness"),
    ("normal", "Normal"),
)


class Window(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("USDSimplePBR")
        self.setWindowTitle("USD -> Maya Materials | " + __version__)
        self.setWindowFlags(self.windowFlags() & ~QtCore.Qt.WindowContextHelpButtonHint)
        self.resize(820, 580)
        self.setMinimumWidth(720)
        self.setFont(QtGui.QFont("Segoe UI", 10))
        self.setStyleSheet(
            """
            QDialog { background:#272e36; }
            QLabel,QCheckBox { color:#e4eaee; font-size:13px; }
            QLineEdit,QComboBox,QPlainTextEdit { background:#1d242b; color:#e4eaee; padding:6px; }
            QPushButton { background:#3c4752; color:#e4eaee; padding:7px 12px; }
            QPushButton:disabled { color:#89949e; }
            QGroupBox { color:#e4eaee; font-size:13px; }
        """
        )
        self.result = None
        self.inspection = None
        self.overrides = {}
        self.busy = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        self.heading = QtWidgets.QLabel("USD → Standard Surface")
        self.heading.setStyleSheet("color:#7cddce;font-size:22px;font-weight:600")
        layout.addWidget(self.heading)
        introduction = QtWidgets.QLabel(
            "Choose a USD and target material to import geometry and connect textures."
        )
        introduction.setWordWrap(True)
        layout.addWidget(introduction)
        file_row = QtWidgets.QHBoxLayout()
        file_row.addWidget(QtWidgets.QLabel("USD File"))
        self.path = QtWidgets.QLineEdit()
        self.path.setObjectName("simpleUsdPath")
        self.path.setPlaceholderText("Select a .usd / .usda / .usdc file")
        self.path.textChanged.connect(self.path_changed)
        self.path.editingFinished.connect(self.inspect)
        self.browse_button = QtWidgets.QPushButton("Browse USD...")
        self.browse_button.clicked.connect(self.browse)
        file_row.addWidget(self.path, 1)
        file_row.addWidget(self.browse_button)
        layout.addLayout(file_row)
        mode_row = QtWidgets.QHBoxLayout()
        mode_row.addWidget(QtWidgets.QLabel("Convert To"))
        self.material_mode = QtWidgets.QComboBox()
        self.material_mode.setObjectName("simpleMaterialMode")
        self.material_mode.addItem("Maya Standard Surface (PBR)", "pbr")
        self.material_mode.addItem("Maya Phong (Preview Approximation)", "phong_preview")
        mode_row.addWidget(self.material_mode, 1)
        layout.addLayout(mode_row)
        self.target_row = QtWidgets.QWidget()
        target_layout = QtWidgets.QHBoxLayout(self.target_row)
        target_layout.setContentsMargins(0, 0, 0, 0)
        target_layout.addWidget(QtWidgets.QLabel("Material for Texture Overrides"))
        self.target = QtWidgets.QComboBox()
        self.target.currentIndexChanged.connect(self.target_changed)
        target_layout.addWidget(self.target, 1)
        layout.addWidget(self.target_row)
        self.target_row.hide()
        texture_box = QtWidgets.QGroupBox("Four PBR Maps | Leave blank to use the USD material")
        grid = QtWidgets.QGridLayout(texture_box)
        self.channel_fields = {}
        self.channel_buttons = {}
        for row, (key, label) in enumerate(CHANNELS):
            grid.addWidget(QtWidgets.QLabel(label), row, 0)
            field = QtWidgets.QLineEdit()
            field.setObjectName("simple_" + key)
            field.setClearButtonEnabled(True)
            field.setPlaceholderText("Use the USD texture/value, or browse for a replacement")
            field.textChanged.connect(lambda text, k=key: self.channel_changed(k, text))
            button = QtWidgets.QPushButton("Browse...")
            button.clicked.connect(lambda checked=False, k=key: self.choose_texture(k))
            grid.addWidget(field, row, 1)
            grid.addWidget(button, row, 2)
            self.channel_fields[key] = field
            self.channel_buttons[key] = button
        grid.setColumnStretch(1, 1)
        layout.addWidget(texture_box)
        self.hint = QtWidgets.QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.more = QtWidgets.QPushButton("More Options")
        self.more.setCheckable(True)
        self.more.toggled.connect(self.toggle_options)
        layout.addWidget(self.more, alignment=QtCore.Qt.AlignLeft)
        self.options = QtWidgets.QWidget()
        options_layout = QtWidgets.QVBoxLayout(self.options)
        options_layout.setContentsMargins(0, 0, 0, 0)
        self.flip_normal_y = QtWidgets.QCheckBox(
            "Flip Normal Green Channel (for DirectX maps when needed)"
        )
        self.output_directory = QtWidgets.QLineEdit()
        self.output_directory.setPlaceholderText(
            "Texture output folder: blank uses Maya_PBR_Textures beside the USD"
        )
        options_layout.addWidget(self.flip_normal_y)
        options_layout.addWidget(self.output_directory)
        layout.addWidget(self.options)
        self.options.hide()
        self.import_button = QtWidgets.QPushButton("Import USD and Create PBR Materials")
        self.import_button.setObjectName("simpleImportPBR")
        self.import_button.setMinimumHeight(44)
        self.import_button.setStyleSheet(
            "background:#227e73;font-size:15px;font-weight:600;color:white"
        )
        self.import_button.clicked.connect(self.load)
        layout.addWidget(self.import_button)
        import maya.cmds as cmds

        self.status = QtWidgets.QLabel(
            "Ready | Maya {}, centimeters, Y-up".format(cmds.about(version=True))
        )
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        bottom = QtWidgets.QHBoxLayout()
        self.select_model_button = QtWidgets.QPushButton("Select Geometry")
        self.select_material_button = QtWidgets.QPushButton("Select Materials")
        self.sample_button = QtWidgets.QPushButton("PBR Sample")
        self.advanced_button = QtWidgets.QPushButton("Advanced Tools")
        self.select_model_button.clicked.connect(lambda: self.select(False))
        self.select_material_button.clicked.connect(lambda: self.select(True))
        self.sample_button.clicked.connect(self.sample)
        self.advanced_button.clicked.connect(self.advanced)
        for button in (
            self.select_model_button,
            self.select_material_button,
            self.sample_button,
            self.advanced_button,
        ):
            bottom.addWidget(button)
        layout.addLayout(bottom)
        self.details = QtWidgets.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(140)
        self.details.hide()
        self.details_button = QtWidgets.QPushButton("Show Details")
        self.details_button.setCheckable(True)
        self.details_button.toggled.connect(self.details.setVisible)
        self.details_button.toggled.connect(
            lambda checked: self.details_button.setText(
                "Hide Details" if checked else "Show Details"
            )
        )
        layout.addWidget(self.details_button, alignment=QtCore.Qt.AlignLeft)
        layout.addWidget(self.details)
        self.material_mode.currentIndexChanged.connect(self.mode_changed)
        self.mode_changed()
        self.update_buttons()

    def mode_changed(self, *args):
        phong = self.material_mode.currentData() == "phong_preview"
        name = "Phong" if phong else "Standard Surface"
        self.heading.setText("USD → " + name)
        self.import_button.setText("Import USD and Create " + name + " Materials")
        self.hint.setText(
            "Phong preview: Roughness controls highlight width; Metallic approximates diffuse and specular color. Results differ from PBR."
            if phong
            else "Metallic / Roughness use grayscale maps; Normal uses RGB. Authored ORM channels are extracted automatically."
        )
        if self.inspection:
            self.status.setText(
                "Selected " + name + ". Textures will connect on import. Undo is supported."
            )

    def update_buttons(self):
        self.import_button.setEnabled(bool(self.path.text().strip()) and not self.busy)
        for widget in (
            self.path,
            self.browse_button,
            self.target,
            self.material_mode,
            self.more,
            self.output_directory,
            self.flip_normal_y,
            self.sample_button,
            self.advanced_button,
            *self.channel_fields.values(),
            *self.channel_buttons.values(),
        ):
            widget.setEnabled(not self.busy)
        self.select_model_button.setEnabled(bool(self.result) and not self.busy)
        self.select_material_button.setEnabled(
            bool(self.result and self.result.get("materials")) and not self.busy
        )

    def toggle_options(self, visible):
        self.options.setVisible(visible)
        self.more.setText("Fewer Options" if visible else "More Options")

    def path_changed(self):
        self.inspection = None
        self.overrides = {}
        self.target.blockSignals(True)
        self.target.clear()
        self.target.blockSignals(False)
        self.target_row.hide()
        self.target_changed()
        self.status.setText("File selected. It will be checked before import.")
        self.update_buttons()

    def browse(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Select USD", self.path.text(), "USD (*.usd *.usda *.usdc)"
        )
        if path:
            self.path.setText(path)
            self.inspect()

    def inspect(self):
        if self.busy or not self.path.text().strip():
            return False
        try:
            report = core.inspect_file(self.path.text().strip())
            problems = report["errors"] + report["pbr_errors"]
            if problems:
                raise core.ToolError("\n".join(problems))
            self.inspection = report
            current = self.target.currentData()
            self.target.blockSignals(True)
            self.target.clear()
            for plan in report["pbr_materials"]:
                self.target.addItem(plan["path"], plan["path"])
            if any(
                b["material"] is None or any(s["material"] is None for s in b["subsets"])
                for b in report["pbr_bindings"]
            ):
                self.target.addItem("Geometry without a material binding", "__unbound__")
            if self.target.count() == 0:
                self.target.addItem("No geometry materials", "__unbound__")
            if current is not None and self.target.findData(current) >= 0:
                self.target.setCurrentIndex(self.target.findData(current))
            self.target.blockSignals(False)
            self.target_row.setVisible(self.target.count() > 1)
            self.target_changed()
            self.status.setText(
                "Ready | {} meshes, {} materials.".format(
                    report["meshes"], len(report["pbr_materials"])
                )
            )
            return True
        except Exception as error:
            self.inspection = None
            self.error(error)
            return False

    def target_changed(self, *args):
        target = self.target.currentData() or "__unbound__"
        values = self.overrides.get(target, {})
        plan = next(
            (p for p in (self.inspection or {}).get("pbr_materials", []) if p["path"] == target),
            None,
        )
        for key, field in self.channel_fields.items():
            field.blockSignals(True)
            field.setText(values.get(key, ""))
            data = plan["inputs"][key] if plan else {}
            if "texture" in data:
                texture = data["texture"]
                field.setPlaceholderText(
                    "USD: "
                    + Path(texture["path"]).name
                    + (" -> extract to a separate map" if key in ("roughness", "metallic") else "")
                )
                field.setToolTip(texture["path"])
            else:
                field.setPlaceholderText("USD value/default; browse for a texture")
                field.setToolTip("Clear the manual path to use the original USD value.")
            field.blockSignals(False)

    def channel_changed(self, key, text):
        target = self.target.currentData() or "__unbound__"
        values = self.overrides.setdefault(target, {})
        if text.strip():
            values[key] = text.strip()
        else:
            values.pop(key, None)

    def choose_texture(self, key):
        if not self.inspection and not self.inspect():
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Select " + dict(CHANNELS)[key] + " Texture",
            self.channel_fields[key].text(),
            "Images (*.png *.jpg *.jpeg)",
        )
        if path:
            self.channel_fields[key].setText(path)

    def load(self):
        if self.busy or not self.inspect():
            return
        self.busy = True
        mode = self.material_mode.currentData()
        name = "Phong" if mode == "phong_preview" else "Standard Surface"
        self.status.setText(
            "Importing and connecting "
            + name
            + ". Review any first-time plugin security prompt in Maya."
        )
        self.update_buttons()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents)
        try:
            result = core.load_file(
                self.path.text().strip(),
                mode,
                flip_normal_y=self.flip_normal_y.isChecked(),
                texture_output_directory=self.output_directory.text().strip(),
                material_overrides={k: v for k, v in self.overrides.items() if v},
            )
            self.result = result
            self.status.setText(
                "Done | {} meshes, {} {} materials. Undo is supported.".format(
                    result["native_mesh_paths"], len(result["materials"]), name
                )
            )
            lines = ["[Imported] " + result["root"]]
            lines += [
                "[{}] {}".format(t.get("usage", "Texture"), t["path"]) for t in result["textures"]
            ]
            lines += ["[Note] " + w for w in result["warnings"]]
            lines += ["Generated textures are retained for Redo and saved scenes."]
            self.details.setPlainText("\n".join(lines))
            target = self.target.currentData()
            plan = next(
                (
                    m
                    for m in result["materials"]
                    if m.get("usd_material") == (None if target == "__unbound__" else target)
                ),
                None,
            )
            if plan:
                for key, field in self.channel_fields.items():
                    texture = plan.get("channel_textures", {}).get(key)
                    if texture and not field.text():
                        field.setPlaceholderText("Connected: " + Path(texture["path"]).name)
                        field.setToolTip(texture["path"])
        except Exception as error:
            self.error(error)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.busy = False
            self.update_buttons()

    def error(self, error):
        self.status.setText("Not completed: " + str(error).splitlines()[0])
        self.details.setPlainText(str(error))
        self.details_button.setChecked(True)

    def select(self, materials):
        try:
            if self.result:
                core.select_result(self.result, materials)
        except Exception as error:
            self.error(error)

    def sample(self):
        self.path.setText(str(BASE / "usd_learning/05_pbr_separate_textures.usda"))
        self.inspect()

    def advanced(self):
        from .ui import show

        show()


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
    _WINDOW = Window(wrapInstance(int(pointer), QtWidgets.QWidget) if pointer else None)
    _WINDOW.show()
    return _WINDOW
