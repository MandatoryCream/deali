import json
from pathlib import Path

from django.conf import settings


def customer_asset_paths():
    """Return the compiled customer SPA entry files from Vite's manifest.

    The customer build runs during the Render deploy and writes its manifest to
    ``api/static/customer/.vite/manifest.json``. When the build is missing
    (fresh checkout, tests, failed deploy) the caller can show a clear message
    instead of a broken page.
    """

    manifest_path = Path(settings.DEALI_CUSTOMER_MANIFEST)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    entry = manifest.get("src/main.tsx")
    if not entry:
        entry = next(
            (
                value
                for value in manifest.values()
                if isinstance(value, dict) and value.get("isEntry")
            ),
            None,
        )
    if not isinstance(entry, dict) or not entry.get("file"):
        return None

    css_files = entry.get("css") or []
    return {
        "customer_js": f"customer/{entry['file']}",
        "customer_css": f"customer/{css_files[0]}" if css_files else None,
    }
