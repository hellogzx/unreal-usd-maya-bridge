# English Edition - v0.11.0

The simple window, Advanced Tools panel, inspection messages, errors and optional
Unreal exporter UI are in English. This changes the tool's language; it does not
rename your geometry, materials or USD prims, or change Maya's application language.

## Install and launch

1. Extract the complete ZIP to a permanent folder, for example
   `D:/Tools/UnrealUSDMayaBridge`. Keep all files and subfolders together.
2. Save your work. Restart Maya when upgrading from an older copy, so cached Python
   modules come from the new folder.
3. Drag `launch_usd_pbr_simple.py` into a Maya viewport.
4. For a permanent shelf button, drag `install_usd_tool.py` into the viewport.
   This creates the `USDSceneTool` shelf and a **USD** button referring to this folder.
5. If Maya asks to load `usd_scene_tool_undo.py`, review its location and make the
   authorization choice yourself. This plugin provides complete import Undo/Redo.

The installer does not change startup scripts or security settings. The tool
does not require MCP, a command port, an AI service, or a pip installation.

## Import a USD

1. Click **Browse USD...** and select the root `.usd`, `.usda` or `.usdc` file.
2. Under **Convert To**, select **Maya Standard Surface (PBR)** or
   **Maya Phong (Preview Approximation)**.
3. Leave map fields blank to use the textures or values already authored in USD.
4. Click **Import USD and Create Standard Surface Materials** (or **Phong Materials**).
5. Click **Select Geometry**, then use **F** to frame it and **6** to enable textured
   viewport display. **Select Materials** selects the most recent import's materials.

**PBR Sample** selects the bundled synthetic sample; click Import to load it.
Imports add new objects to your current scene. Use Maya Undo/Redo to revert/reapply.

## Four independent maps

| Field | Standard Surface connection | Color space |
| --- | --- | --- |
| Base Color | `baseColor` | sRGB |
| Metallic | `metalness` | Raw |
| Roughness | `specularRoughness` | Raw |
| Normal | Tangent-space `bump2d` to `normalCamera` | Raw |

Use **Browse...** beside a field to override that channel with a PNG/JPEG. Clear
the field to restore the USD value. For multiple materials, **Material for Texture
Overrides** chooses which material receives the replacements.

Manual Metallic and Roughness maps must be separate grayscale images. If the USD
already specifies ORM channel connections, leaving fields blank lets the tool
extract the relevant channels. Normal must have its own RGB image.

## Options and diagnostics

- **More Options** exposes **Flip Normal Green Channel** and the texture output folder.
- A blank output folder uses `Maya_PBR_Textures` beside the source USD.
- Generated textures are retained for Redo and saved scenes. Keep them with your project.
- **Show Details** displays connected images, notes and import errors.
- **Advanced Tools** opens inspection, legacy Phong import, USD Stage, source reports
  and static camera controls. **Match Source Frame** changes output dimensions and
  pixel aspect explicitly and supports Undo.

Use centimeters and Y-up in both the USD and Maya scene. Static UsdPreviewSurface
materials with st UVs and repeat wrapping are supported. Phong is an editable
preview approximation, not physically equivalent PBR shading.

Animation, skeletons, UDIMs, MaterialX, Gazebo, transparency, displacement, emission,
UV transforms and arbitrary Unreal material graphs are outside the current scope.

## Maya 2024 testing

v0.11.0 passed interactive English UI, four-map Standard Surface/Phong, manual
override, error-handling and Undo/Redo tests on Windows / Maya 2024 /
Maya USD 0.22.0 / USD SDK 0.22.11. Details are recorded in
[validation notes](VALIDATION.md). That installation's isolated mayapy initialization
fails before loading the tool, so isolated recovery and save/reopen are separate
from interactive acceptance. Maya's own dialogs and third-party errors retain
their original language.
