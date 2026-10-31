# UNATCO Continues on Linux — compatibility preview

The game still runs through Wine, Proton or Bottles. This release adapts installation; it is not a native Linux port of Deus Ex. The mod packages and patches are the published 0.1.0 content. Linux gameplay verification is pending.

## Bottles / Wine EXE

1. Close the game. Download the **DeusEx** installer for Original or **Revision** installer for Revision.
2. In the bottle containing your game, choose **Run executable** and select the installer. Use the game's existing bottle/prefix. Installing into a new bottle gives it different Documents settings.
3. Select the game folder. For Revision choose the parent Deus Ex folder containing `Revision/System/Revision.exe`.
4. Select the folder of the INI files actually used by your launcher. Original normally uses `System/DeusEx.ini` and `System/User.ini`; Kentie/Deus Exe can use `Documents/Deus Ex/System` inside the prefix. Existing custom key bindings are preserved. Paths for maps and packages are repaired independently.
5. Continue. The installer checks all source maps before installing. An unsupported original map causes a visible error, rather than a partial successful install.

The EXE includes an isolated, portable **32-bit Python runtime** and its license. It does not need PowerShell, .NET, pip or a separately installed Windows Python. Bottles/Wine must support the Windows APIs required by Python 3.13 and the game; use a Windows 10 configuration. Test both 32-bit and 64-bit prefixes before declaring this release fully supported.

For Steam/Proton use the game's existing prefix (`steamapps/compatdata/6910/pfx` for Original; Revision has its own app prefix). Do not add the installer as a separate Steam game and expect it to share the game's Documents folder. The native ZIP below avoids running an installer through Proton.

Bottles installed through Flatpak may need access to the game's Steam library or external drive. See [Bottles Steam-prefix permissions](https://docs.usebottles.com/flatpak/cant-enable-steam-proton-manager).

## Native Linux installation ZIP

Extract the matching `UNATCO-Continues-*-Linux-0.1.1.zip`. Requires Python **3.9+**, standard library only. In the extracted folder:

```sh
sh install.sh check --game '/path/to/steamapps/common/Deus Ex'
sh install.sh install --game '/path/to/steamapps/common/Deus Ex'
```

For a Kentie profile, specify the INI folder explicitly (recommended):

```sh
sh install.sh install --game '/path/to/Deus Ex' \
  --config-dir '/path/to/prefix/drive_c/users/steamuser/Documents/Deus Ex/System'
```

Alternatively pass `--prefix '/path/to/prefix'` so the installer can find that prefix's Documents profile. Prefixes can be Bottles, Proton or ordinary Wine prefixes. If your launcher uses custom `INI=`/`USERINI=` filenames, those are not automatically supported: this version accepts the standard filenames in an explicit directory.

For Revision, use its ZIP and point to either the main Deus Ex folder or the Revision folder. Its normal INI files are `Revision/System/Revision.ini` and `RevisionUser.ini`.

Filenames are resolved without case sensitivity, while keeping their actual Linux casing. Paths containing spaces and Unicode characters are supported. Original `Maps/` and save files are never overwritten. A record in `UnatcoMaps/.unatco-install.json` keeps original versions of overwritten files for rollback/uninstall.

## Start the mod

Start the game normally, **load a save or begin a game**, press **T**, delete `Say`, and type:

```text
exec unatcostart.txt
```

Open the scene menu with `exec unatco.txt`, or **Home** if it was unassigned. This Home binding executes the file directly. `exec unatcopaul.txt` jumps to the choice with Paul. Revision also has the short aliases `unatcostart` and `unatco` when alias slots are available.

If nothing happens, record the console error and check which INI files the launcher uses. The installer log prints the selected game/configuration paths. Do not copy a game's INI over a Documents INI: that can replace unrelated settings.

## Uninstall / repair

Use the same installation method and path representation used to install. For EXE installations use the registered uninstaller inside the same bottle. For native ZIP installations:

```sh
sh install.sh uninstall --game '/path/to/Deus Ex'
# Revision:
sh install.sh uninstall --target revision --game '/path/to/Deus Ex'
```

Close the game first. Uninstall restores original files when still unchanged, removes only the mod's INI additions after unrelated setting changes, and retains mod files edited since installation. Do not use the older PowerShell uninstaller for these installations: it removes the whole mod directory, including user edits.

Rerunning `install` repairs configuration and is idempotent. Edited mod maps/packages cause a visible refusal before changes; back them up before reinstalling. If a source map has a different hash, use a supported clean copy of Original GOTY / Revision. Failed checks do not change game/configuration files.

## Verification scope

Prepared on Windows. Portable backend, map reconstruction hashes, INI repairs, rollback, uninstall and the EXE installation flow are tested on isolated copies there. These checks do not verify actual Wine/Proton/Bottles behavior. This is a compatibility preview. Test installation, starting the campaign, Home, travelling between maps, save/load and uninstall on a Linux PC in the intended runner/prefix before treating Linux gameplay as verified.

## Rebuilding on Windows

The compatibility release uses reviewed payloads extracted from the two published 0.1.0 installers (packages and patches retain their exact hashes). The builder accepts either those old Setup folders under `vanilla/` and `revision/`, or a previous portable build's `payload/` directory. It never silently substitutes current development packages.

Download the official [Python 3.13.17 embeddable win32 ZIP](https://www.python.org/downloads/release/python-31317/) and keep it outside source control. Its expected SHA-256 is pinned in `tools/build_portable_installers.py`; the runtime's own license is shipped with EXEs.

```text
python tools/build_installers.py --base-payload-dir build/installer/portable/payload --runtime-zip path/to/python-3.13.17-embed-win32.zip --output build/installer/portable-next
```

Use a new output directory to keep the reviewed previous build intact. Add `--zip-only` to build the Linux ZIPs without Inno Setup or a Windows runtime. Unit tests use synthetic maps and can run on Linux and Windows without owning the game:

```text
python -m unittest discover -s installer/tests -v
```

The repository's installer workflow runs these tests on Ubuntu and Windows after the changes are pushed. It does not exercise real Wine or gameplay, and was not run as part of the local Windows verification.
