"""Repository rules: version, translations."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "signalduino_hub"


def _keys(data: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        keys |= _keys(value, path) if isinstance(value, dict) else {path}
    return keys


def test_manifest_version_matches_changelog() -> None:
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    first = next(
        line for line in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines() if line.startswith("## ")
    )
    assert first[3:].strip() == manifest["version"]


def test_translations_complete() -> None:
    strings = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    en = json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8"))
    de = json.loads((COMPONENT / "translations" / "de.json").read_text(encoding="utf-8"))
    assert strings == en
    assert _keys(en) == _keys(de)


def test_services_documented() -> None:
    en = json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8"))
    import yaml

    services = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
    assert set(services) == set(en["services"])
    for name, service in services.items():
        assert set(service["fields"]) == set(en["services"][name]["fields"]), name


def test_translations_have_no_html() -> None:
    """hassfest refuses strings with < or > (they look like HTML)."""
    for path in [COMPONENT / "strings.json", *(COMPONENT / "translations").glob("*.json")]:
        text = path.read_text(encoding="utf-8")
        assert "<" not in text and ">" not in text, path.name


def test_brand_icon() -> None:
    from PIL import Image

    for name, size in (("icon.png", 256), ("icon@2x.png", 512)):
        with Image.open(COMPONENT / "brand" / name) as image:
            assert image.size == (size, size)
            assert image.mode == "RGBA"
