<h1 align="center">3DS Texture Forge</h1>

<p align="center"><strong>Extract textures. Preserve the originals. Create something new.</strong></p>

<p align="center">A Nintendo 3DS texture extraction and preservation toolkit for artists, modders, and preservationists.</p>

<p align="center">
  <a href="https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1"><strong>Studio 3.0 Preview</strong></a> ·
  <a href="https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/v2.1.0">Classic 2.1</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="https://github.com/ZoomiesZaggy/3DS-Texture-Forge/issues">Report an issue</a>
</p>

---

## Studio 3.0 Preview 1 is here

The new generation of Texture Forge brings extraction, texture viewing, PNG export, and pack creation into a project-based workflow on Windows and Android.

| Platform | Download | Release channel |
| :--- | :--- | :--- |
| Windows x64 | **[Studio 3.0 Preview 1 · ZIP](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/Texture-Forge-3.0.0-preview.1-windows-x64.zip)** | Preview · unsigned |
| Android | **[Studio 3.0 Preview 1 · APK](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/Texture-Forge-3.0.0-preview.1.apk)** | Preview · signed |
| Windows | [Classic 2.1.0 · EXE](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/v2.1.0/3DS-Texture-Forge-v2.1.0.exe) | Stable |

[Studio release notes](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1) · [Studio SHA-256 manifest](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/SHA256SUMS.txt) · [All releases](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases)

> [!IMPORTANT]
> Studio is an early preview. Start a fresh project and retain backups. The Windows build refuses older project schemas rather than modifying them. The Android build has been validated in an emulator, not across physical devices.

## A note from the founder

The original statement from the Classic era, preserved exactly as written:

> **A note on how this was built:** This tool was developed entirely with Claude (Anthropic's AI assistant). Weeks of diligent prompting, oversight, and iteration. Not a weekend vibe-coding session. I want to be upfront about that because the community has complicated feelings about AI, and those feelings are valid. My position: AI writing code is a tool, the same way a compiler is a tool. AI generating art is a different conversation, one I personally land on the opposite side of. Which is exactly why this tool exists. It extracts raw source textures from 3DS ROMs so that artists, modders, and preservationists can do the painstaking, skilled, human work of redrawing, remastering, and reimagining them properly. **The extraction is automated. The artistry is yours.**

Studio 3.0 continues the project under the founder's direction with additional AI-assisted engineering and independent verification. The commitment to human-created art remains unchanged.

## Built for the people who make texture packs

The AYN Thor and Azahar helped inspire Texture Forge: a renewed opportunity to enjoy Nintendo 3DS games on modern hardware and to give artists a better starting point for restoration.

Getting at those original textures shouldn't require stitching together incompatible tools. Texture Forge makes that first step easier, so more of your time can go into the work that matters.

| 1. Extract | 2. Inspect | 3. Create | 4. Build a pack |
| :--- | :--- | :--- | :--- |
| Open a supported, decrypted game dump. | Find and export the textures you want to work on. | Restore or redraw them in your own art tools. | Prepare a pack and test it in your target emulator. |

The extraction is the automated part. The creative work belongs to you.

## Which edition should I use?

| | **Studio 3.0 Preview 1** | **Classic 2.1.0** |
| :--- | :--- | :--- |
| Designed for | Exploring a new project-based workflow | Established texture extraction and pack workflows |
| Available builds | Windows x64 and Android | Windows executable; Classic source available |
| Release status | Early preview | Stable |
| Source availability | Application packages only | MIT-licensed Classic repository |
| Recommended projects | Fresh Studio projects | Existing Classic workflows |
| Start here | [Studio release notes](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1) | [Classic release notes](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/v2.1.0) |

**Not sure?** Use Classic if you need its established workflow today. Try Studio if you want to explore the new experience and help identify preview issues.

## Getting started

### Studio Preview

1. Download the exact Windows ZIP or signed Android APK from the [Preview 1 release](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1).
2. Compare its SHA-256 hash with the [published manifest](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/studio-3.0-preview.1/SHA256SUMS.txt).
3. On Windows, extract the entire ZIP and launch the application from the extracted folder. On Android, follow your device's installation prompts for the verified APK.
4. Create a new project from a supported decrypted game dump you have the right to use. Export textures and explore the pack workflow.

Windows Preview is unsigned, and Windows may display a security warning or block it. Do not disable security protections to run it. Android validation has been performed in an emulator; physical-device compatibility remains unverified.

### Classic

Download the [Classic Windows executable](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/v2.1.0/3DS-Texture-Forge-v2.1.0.exe) and its [SHA-256 checksum](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/download/v2.1.0/3DS-Texture-Forge-v2.1.0.sha256). For command-line usage, development, and extension points, read the [Classic reference](docs/CLASSIC-REFERENCE.md).

> [!NOTE]
> The automatic GitHub source ZIP and TAR archives attached to Studio Preview releases contain **Classic source, not Studio source**. Download the named Studio application packages to use Studio.

## Preview status and limitations

Preview 1 has passed the packaged Windows and Android workflow checks described in the release notes. It is not a claim of complete game or format coverage.

- **Project compatibility:** Windows rejects legacy development projects before writing; Android imports older projects as copies. Prefer fresh projects.
- **Texture packs:** Studio naming and hash rules have been verified at source level. Interchange with Classic packs and replacement inside a running emulator have not been validated for this Preview.
- **Format coverage:** some content is unsupported, partial, provisional, or deliberately withheld pending verification. CRILAYLA remains provisional; affected Ever Oasis cubemap and HILO8 records are withheld.
- **Performance:** real-world extraction performance has not been fully characterized.
- **Updates:** manual downloads during Preview. See the release notes for signing and Android upgrade behavior.

Read the [complete Preview 1 release notes](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1) before relying on a Studio workflow.

## Documentation

| Guide | What you'll find |
| :--- | :--- |
| [Documentation home](docs/README.md) | Installation, checksum verification, edition guidance, and issue reporting |
| [Classic technical reference](docs/CLASSIC-REFERENCE.md) | Original technical README, preserved as a historical record |
| [Classic code overview](docs/CODE_OVERVIEW.md) | Architecture and implementation details |
| [Classic release notes](docs/release-notes/v2.1.0.md) | Version 2.1 changes and validation |
| [Release history](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases) | Published builds, provenance, and known limitations |

## Feedback and contributions

If something doesn't work, [open an issue](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/issues) and include:

- Your edition, exact version, and operating system.
- What you expected, what happened, and how to reproduce it.
- Relevant non-sensitive diagnostics and, when useful, a screenshot of the application.

Do not attach ROMs, decryption keys, copyrighted game assets, or sensitive logs. Classic source contributions are welcome through reviewed pull requests; Studio Preview implementation is not published in this repository.

## License

Classic repository source is licensed under the [MIT License](LICENSE). Studio Preview distribution terms and bundled third-party notices are described in the [release notes](https://github.com/ZoomiesZaggy/3DS-Texture-Forge/releases/tag/studio-3.0-preview.1) and included with the relevant package.

Texture Forge is an independent project and is not affiliated with Nintendo or Azahar. Game names and trademarks belong to their respective owners. Use only content you have the right to access and modify.
