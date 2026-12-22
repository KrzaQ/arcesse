"""Install one fixed Camoufox build.

`camoufox fetch` always takes the newest build, so a rebuild of the image would
silently change the browser.
"""

import hashlib

from camoufox.addons import DefaultAddons, maybe_download_addons
from camoufox.locale import download_mmdb
from camoufox.pkgman import CamoufoxFetcher, Version

VERSION = "135.0.1"
RELEASE = "beta.24"
SHA256 = {
    "x86_64": "61e1ec455e021720af38a5cc5ff7566121363cb5b82b72f24e381ba2676a4888",
    "arm64": "11c4ef8277e7eca4ebbf1970048b76734ff87d5cb7e180336dd0cbe33bf93e41",
}


class PinnedFetcher(CamoufoxFetcher):
    def fetch_latest(self) -> None:
        self._version_obj = Version(release=RELEASE, version=VERSION)
        self._url = (
            "https://github.com/daijro/camoucat/releases/download/"
            f"v{VERSION}-{RELEASE}/camoufox-{VERSION}-{RELEASE}-lin.{self.arch}.zip"
        )

    def extract_zip(self, zip_file) -> None:
        zip_file.seek(0)
        actual = hashlib.file_digest(zip_file, "sha256").hexdigest()
        if actual != SHA256[self.arch]:
            raise RuntimeError(f"Wrong checksum for {self._url}: {actual}")
        zip_file.seek(0)
        super().extract_zip(zip_file)


PinnedFetcher().install()
download_mmdb()
maybe_download_addons(list(DefaultAddons))
