from whitenoise.storage import CompressedManifestStaticFilesStorage


class DealiStaticFilesStorage(CompressedManifestStaticFilesStorage):
    """Serve hashed assets in production without breaking local/test runs.

    Tests and fresh development checkouts do not have a collected manifest.
    Falling back to the original static URL keeps ``{% static %}`` usable while
    production still benefits from WhiteNoise's compression and hashing.
    """

    manifest_strict = False

    def stored_name(self, name):
        try:
            return super().stored_name(name)
        except ValueError:
            # No collected manifest (tests or a fresh checkout). Serve the
            # original path; WhiteNoise still finds it once collected.
            return f"{self.base_url}{name.lstrip('/')}"
