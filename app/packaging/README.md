# Windows builds

For everyday testing, quit the portable launcher and double-click `build.bat`
in the project root. It rebuilds the portable folder and opens Studio when
the build succeeds. The installer and ZIP stay unchanged.

Use 64-bit Python 3.14, a Gyan FFmpeg full build with ffmpeg.exe and ffprobe.exe
on PATH, and Inno Setup 7 with ISCC.exe on PATH or in app/build/inno.
Use a dedicated virtual environment. From the project root, run these PowerShell commands.

```powershell
python -m venv app/build/env
app/build/env/Scripts/python.exe -m pip install -r app/packaging/requirements-build.txt
app/build/env/Scripts/python.exe app/packaging/build.py
python app/packaging/test_package.py "release/Audiobook Studio"
```

Close the release copy before rebuilding. PyInstaller replaces the generated
release/Audiobook Studio folder. Keep only generated output there. The build
copies UI resources, generates the icon and default background, bundles the
media tools with notices and creates a ZIP and a per-user installer.
Use --freeze-only to build the application folder without Inno Setup.

The test opens a temporary launcher and checks local video creation, splitting,
stream formats and history. It redirects the browser launch to a URL capture
script and uses a temporary Windows data directory.

Share only one of the two release archives (Setup EXE or ZIP). The source
tree can contain credentials, projects and media. Review third-party licenses
and corresponding source distribution requirements before public distribution.
The build produces unsigned executables.
