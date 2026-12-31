"""Package the existing VibeLyrics distribution and generate Store images."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image, ImageOps


REPO_ROOT = Path(__file__).resolve().parents[2]
MAKEAPPX = Path(r"C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\makeappx.exe")
VERSION = "1.2.0.0"
BACKGROUND = "#11101D"
LANCZOS = Image.Resampling.LANCZOS

MANIFEST = rf"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
         xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
         IgnorableNamespaces="uap rescap">
  <Identity Name="TECHYpranav07.VibeLyrics" Publisher="CN=53B631AE-387B-4B2B-84C1-1402700D66DB" Version="{VERSION}" ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>VibeLyrics</DisplayName>
    <PublisherDisplayName>TECHYpranav07</PublisherDisplayName>
    <Logo>Assets\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources>
    <Resource Language="en-us" />
  </Resources>
  <Applications>
    <Application Id="VibeLyrics" Executable="VibeLyrics\VibeLyrics.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="VibeLyrics"
                          Description="Your lyrics. Over every window. Floating synced lyrics with 1-click Aa romanization."
                          BackgroundColor="transparent"
                          Square150x150Logo="Assets\Square150x150Logo.png"
                          Square44x44Logo="Assets\Square44x44Logo.png">
        <uap:DefaultTile Wide310x150Logo="Assets\Wide310x150Logo.png" />
      </uap:VisualElements>
    </Application>
  </Applications>
  <Capabilities>
    <Capability Name="internetClient" />
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
"""


def create_assets(assets, store):
    icon_path = REPO_ROOT / "promo/vibelyrics_icon_512.png"
    if not icon_path.is_file():
        icon_path = REPO_ROOT / "docs/assets/icon.png"
    with Image.open(icon_path) as source:
        icon = source.convert("RGBA")

    logo = store / "VibeLyrics_Logo_300x300.png"
    for path, size in (
        (assets / "StoreLogo.png", 50),
        (assets / "Square44x44Logo.png", 44),
        (assets / "Square150x150Logo.png", 150),
        (logo, 300),
    ):
        icon.resize((size, size), LANCZOS).save(path)

    wide = Image.new("RGBA", (310, 150), BACKGROUND)
    wide.alpha_composite(icon.resize((112, 112), LANCZOS), (99, 19))
    wide.save(assets / "Wide310x150Logo.png")

    preview = REPO_ROOT / "assets/preview.gif"
    frame_index = 10
    if not preview.is_file():
        preview = REPO_ROOT / "assets/preview.png"
        frame_index = 0
    with Image.open(preview) as source:
        source.seek(min(frame_index, getattr(source, "n_frames", 1) - 1))
        frame = source.convert("RGBA")

    canvas = Image.new("RGB", (1920, 1080), BACKGROUND)
    if frame.width >= canvas.width and frame.width * 9 == frame.height * 16:
        frame = frame.resize(canvas.size, LANCZOS)
    else:
        frame = ImageOps.contain(frame, (1760, 990), LANCZOS)
        frame = ImageOps.expand(frame, border=2, fill="#38364A")
    offset = ((canvas.width - frame.width) // 2, (canvas.height - frame.height) // 2)
    canvas.paste(frame, offset, frame)
    screenshot = store / "VibeLyrics_Screenshot_1920x1080.png"
    canvas.save(screenshot)
    return logo, screenshot


def main():
    dist = REPO_ROOT / "dist"
    app = dist / "VibeLyrics"
    executable = app / "VibeLyrics.exe"
    if not executable.is_file():
        raise FileNotFoundError(f"Missing {executable}. Build the VibeLyrics distribution first.")

    staging_dir = REPO_ROOT / "packaging/msix/staging"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    assets = staging_dir / "Assets"
    assets.mkdir(parents=True)
    store = dist / "store_assets"
    store.mkdir(parents=True, exist_ok=True)
    logo, screenshot = create_assets(assets, store)
    (staging_dir / "AppxManifest.xml").write_text(MANIFEST, encoding="utf-8")
    shutil.copytree(app, staging_dir / "VibeLyrics")

    msix_path = dist / f"VibeLyrics_{VERSION}_x64.msix"
    subprocess.run(
        [str(MAKEAPPX), "pack", "/d", str(staging_dir), "/p", str(msix_path), "/o"],
        check=True,
    )
    size = msix_path.stat().st_size
    digest = hashlib.sha256()
    with msix_path.open("rb") as package:
        for chunk in iter(lambda: package.read(1024 * 1024), b""):
            digest.update(chunk)
    print(f"MSIX: {msix_path}")
    print(f"Size: {size:,} bytes ({size / 1_000_000:.2f} MB)")
    print(f"SHA-256: {digest.hexdigest()}")
    print(f"Store logo: {logo}")
    print(f"Store screenshot: {screenshot}")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()
