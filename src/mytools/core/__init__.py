"""Tool implementations. Importing a module registers its tools."""

try:  # iPhone photos (HEIC/HEIF) in every Pillow-based tool
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:  # noqa: BLE001 - optional
    pass
