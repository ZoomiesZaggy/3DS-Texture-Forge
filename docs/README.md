# Texture Forge documentation

[Project home](../README.md) · [All releases](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases) · [Report an issue](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/issues)

## Choose your edition

| Edition | User guide | Developer resources |
| :--- | :--- | :--- |
| Studio 3.0 Preview 1 | [Official release notes and downloads](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1) | Studio binaries only; Studio source is not published here. |
| Classic 2.1.0 | [Official release notes and downloads](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/v2.1.0) | [Classic reference](CLASSIC-REFERENCE.md), [code overview](CODE_OVERVIEW.md) |

Studio is an early preview. Use Classic for its established workflows; do not assume identical project formats, compatibility, or validated texture-pack behavior across editions.

## Install and verify

Always download from the project's official GitHub release page and verify the appropriate SHA-256 value before running an application.

### Windows Studio

1. Download the [Preview ZIP](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/Texture-Forge-3.0.0-preview.1-windows-x64.zip) and [SHA256SUMS.txt](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/SHA256SUMS.txt).
2. In PowerShell, from your download folder, run:

   ```powershell
   Get-FileHash -Algorithm SHA256 .\Texture-Forge-3.0.0-preview.1-windows-x64.zip
   ```

3. Compare the SHA-256 result with the exact ZIP entry in the manifest. If it differs, do not run the file.
4. Extract the entire archive to its own folder, then launch the application. The Preview is unsigned; read the Windows security disclosure in the release notes. Do not turn off Windows protections to run it.
5. Start a fresh Studio project and keep your original projects backed up.

### Android Studio

1. Download the [signed Preview APK](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/Texture-Forge-3.0.0-preview.1.apk) and [SHA256SUMS.txt](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/SHA256SUMS.txt).
2. Before transferring or installing the APK, verify its hash; on Windows PowerShell:

   ```powershell
   Get-FileHash -Algorithm SHA256 .\Texture-Forge-3.0.0-preview.1.apk
   ```

   On macOS:

   ```bash
   shasum -a 256 Texture-Forge-3.0.0-preview.1.apk
   ```

3. Compare the result with the APK entry. Do not install a mismatched file.
4. Transfer the verified package to your Android device and follow its installation prompts. If the device blocks installation, stop rather than broadly weakening its security settings.
5. Use a fresh project for the preview. Emulator workflow testing has passed, but broad physical-device compatibility is not established.

Read the [Preview 1 release notes](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1) for project schemas, the Preview signing identity, manual updates, limitations, and source-archive disclosure.

### Classic

Download the [Classic executable](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/v2.1.0/3DS-Texture-Forge-v2.1.0.exe) and [checksum asset](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/v2.1.0/3DS-Texture-Forge-v2.1.0.sha256); compare the computed SHA-256 with the published value. Follow the [Classic release notes](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/v2.1.0), especially the upgrade note from 2.0.0 concerning Azahar pack regeneration.

## User workflow

1. Start from a supported, decrypted Nintendo 3DS game dump you are entitled to use.
2. Select or extract textures using the appropriate edition.
3. Export PNGs for human restoration or replacement in your preferred art software.
4. Build a texture pack using that edition's pack workflow and independently test it in your target emulator.

Preview 1 pack replacement inside a running emulator and interchange with Classic packs have not been verified. Consult the relevant release's limitations instead of assuming full coverage.

## Classic developer reference

- [Original Classic README](CLASSIC-REFERENCE.md): command-line usage, public API, supported formats, test instructions, historical status, and extension points.
- [Code overview](CODE_OVERVIEW.md): Classic implementation details.
- [Extraction filtering design decision](extraction-filtering-adr.md).
- [Classic 2.1.0 release notes](release-notes/v2.1.0.md).
- [Classic source license](../LICENSE).

The original README is deliberately preserved byte for byte. It describes the Classic-era code and validation at the time of its publication; its statements are not current Studio claims.

## Report a problem

[Open an issue](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/issues) with the edition and version, platform/device, workflow step, expected and actual outcomes, and reproducible steps. Only share non-sensitive diagnostics and screenshots without private paths or copyrighted assets. Never upload ROMs, keys, signing materials, or private project files.

[Return to the project home](../README.md).
