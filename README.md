# Chrome Multi Launcher

A small Windows desktop app. You type **one link**, pick how many Chrome windows you want (for example **1 to 8**), press **Open Chrome**, and every selected Chrome profile opens that link. You can also open them **without a link**.

It uses the Chrome shortcuts you already have on your Desktop:

| Group | Files | Count |
|-------|-------|-------|
| Main  | `1.lnk` ... `45.lnk`   | 45 |
| Minus | `-1.lnk` ... `-30.lnk` | 30 |

Default folder: `C:\Users\<you>\OneDrive\Desktop` (falls back to `Desktop`). You can change it with **Browse** inside the app.

> The group counts (45 and 30) can be changed in `%APPDATA%\ChromeMultiLauncher\config.json` (`main_count`, `minus_count`).

## Install on Windows

1. Open **Releases** and pick the latest version. Every build of `main` is published there.
2. Download `ChromeMultiLauncher-Setup.exe`.
3. Run `ChromeMultiLauncher-Setup.exe` and press **Install**. No admin rights are needed.

The app appears in the Start menu and on the Desktop. Remove it from **Settings > Apps**.

## How to use

1. Type a website link, or leave it empty to open Chrome on a new tab.
2. Click one or more batches (Main or Minus), or **Select all**. For an exact range, type it in **Custom range**, e.g. From `5` to `30`, and pick Main or Minus.
3. Press **Open Chrome**. The same button stops a run.
4. **Close opened** closes the Chrome windows this app opened since it started. Each Chrome opens in a new window for this.

**Settings** holds the shortcut folder, batch size (5, 8, 10 or 15) and the delay between windows.

## How it works

- Without a link, the shortcut is opened exactly like a double-click.
- With a link, the app reads the shortcut (Chrome path, profile arguments, start folder) and starts the same Chrome command again with the link added. Reading shortcuts uses Windows PowerShell, which is already on every Windows PC.
- Your last link, folder and delay are saved in `%APPDATA%\ChromeMultiLauncher\config.json`.

## Get the .exe from GitHub (no Python needed on your PC)

1. Create a new repository on GitHub and push this whole folder:

   ```bash
   git init
   git add .
   git commit -m "Chrome Multi Launcher"
   git branch -M main
   git remote add origin https://github.com/<your-name>/<your-repo>.git
   git push -u origin main
   ```

2. Open the repository, go to **Actions**, and open the **Build Windows EXE** run (about 2-4 minutes).
3. At the bottom of the run, download **Artifacts > ChromeMultiLauncher**. Unzip it to get `ChromeMultiLauncher.exe`.

**Releases:** push a version tag and the exe is also attached to a GitHub Release:

```bash
git tag v1.0.0
git push origin v1.0.0
```

You can also start a build by hand: **Actions > Build Windows EXE > Run workflow**.

## Build on your own PC (optional)

Install Python 3.10+ (tick "Add python.exe to PATH"), then double-click `build.bat`. The result is `dist\ChromeMultiLauncher.exe`.

To run from source: `pip install -r requirements.txt` then `python main.py`.

## Project layout

```
main.py              the window (CustomTkinter)
launcher_core.py     all logic: selection, link cleanup, shortcut reading, launching
tests/test_core.py   unit tests (run on every GitHub build)
assets/icon.ico      app icon
.github/workflows/build.yml   builds the exe on GitHub
build.bat            local build
requirements.txt
```

## Good to know

- **Windows SmartScreen** may warn about the exe ("Windows protected your PC") because it is not code-signed. Click **More info > Run anyway**.
- If a Chrome profile is already open, the link opens as a new tab in that profile's window (unless **new window** is ticked).
- Opening many Chrome windows at once uses a lot of RAM. Start with a small number.
- The app only opens shortcuts and passes your link to them. It does not log in or click anything for you.

## Bangla quick guide

1. Upore link ta boshan.
2. Main ba Minus batch click korun, ba **Custom range** e From `1` To `8` likhun (ba `5` theke `30`). Minus er jonno Minus select korun.
3. **Open Chrome** chapun. Link chhara kholte chaile "Open with this link" switch ta off korun.
4. Exe pete: GitHub e push korun, tarpor **Actions > Artifacts** theke download korun.
