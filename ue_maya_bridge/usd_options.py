"""Export quality policy, shared by UE, Maya report validation and tests."""

DEFAULTS = {
    "nanite_mode": "skip",
    "lod_index": 0,
    "missing_lod": "skip",
    "asset_format": "usdc",
    "include_cameras": True,
}


def normalize_options(options=None):
    if options is not None and not isinstance(options, dict):
        raise ValueError("Export settings must be a dictionary.")
    options = {} if options is None else dict(options)
    unknown = set(options) - set(DEFAULTS)
    if unknown:
        raise ValueError("Unknown export setting: " + ", ".join(sorted(map(str, unknown))))
    result = dict(DEFAULTS, **options)
    if result["nanite_mode"] not in ("skip", "proxy"):
        raise ValueError(
            "Nanite supports skip or render-proxy export only. Full source geometry accuracy is not guaranteed."
        )
    if type(result["lod_index"]) is not int or not 0 <= result["lod_index"] <= 7:
        raise ValueError("LOD must be an integer from 0 to 7.")
    if result["missing_lod"] not in ("skip", "lod0"):
        raise ValueError("The missing LOD policy must be skip or fallback to LOD0.")
    if result["asset_format"] not in ("usda", "usdc"):
        raise ValueError("Geometry asset format must be USDA or USDC.")
    if type(result["include_cameras"]) is not bool:
        raise ValueError("Include cameras must be a boolean.")
    return result


def choose_geometry(lod_count, nanite, options=None):
    options = normalize_options(options)
    if type(lod_count) is not int or lod_count < 1 or type(nanite) is not bool:
        raise ValueError("No readable render LOD data.")
    if nanite and options["nanite_mode"] == "skip":
        raise ValueError(
            "Nanite was skipped by the current settings. Enable fast proxies for approximate geometry."
        )
    requested = options["lod_index"]
    effective = requested
    fallback = requested >= lod_count
    if fallback:
        if options["missing_lod"] == "skip":
            raise ValueError(
                "Requested LOD{}, but the asset has only {} LODs. Skipped by the current policy.".format(
                    requested, lod_count
                )
            )
        effective = 0
    return {
        "requested_lod": requested,
        "effective_lod": effective,
        "lod_fallback": fallback,
        "nanite": nanite,
        "geometry_source": "nanite_render_proxy" if nanite else "render_lod",
        "approximate": nanite,
        "asset_format": options["asset_format"],
    }


def choice_label(choice):
    text = "Nanite render proxy (approximate)" if choice["nanite"] else "Render mesh"
    text += " · LOD{}".format(choice["effective_lod"])
    if choice["lod_fallback"]:
        text += " (fallback from LOD{})".format(choice["requested_lod"])
    return text + " · " + choice["asset_format"].upper()
