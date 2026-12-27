# Audiobook Studio

Audiobook Studio is a Windows app for turning local audio or LibriVox recordings into MP4 videos. Its browser interface runs on your PC. You can edit thumbnails, split long books into parts of up to 11 hours, track exports and optionally upload to a selected YouTube channel.

## Run from source

Use Windows x64 with Python 3.14 including Tk, and FFmpeg and FFprobe on PATH. The FFmpeg build needs libx264 and AAC. NVIDIA encoding is optional.

From the repository root in PowerShell, run these commands once.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r app\requirements.txt
```

Double-click **start.bat**. Keep the console open while the app runs. Close it after jobs finish.

1. Choose **Local audio** or search LibriVox. The library queries Internet Archive on startup.
2. Browse for a background video or place one in `app/input/`. Choose a resolution and quality. Compact preserves motion. Smallest uses the first frame with 48 kb/s mono audio.
3. **Turn off Auto-upload for local exports.** Auto-upload and Public visibility are selected by default. Review your channel and visibility before publishing.
4. Click **Create**. Use **Exports** to open the resulting files.

## Optional services

For YouTube, enable YouTube Data API v3 in your Google project. Import your own Desktop OAuth client JSON using the JSON button, then connect a channel. For a testing project, add your sign-in account as a test user. Keep the downloaded JSON outside the repository.

For Gemini metadata, enter your own key in settings or set the `GEMINI_API_KEY` environment variable. Generation sends the title and author to Google. Review generated metadata before publishing.

## Development

See [Windows builds](app/packaging/README.md) for the separate packaging environment, portable app, installer and smoke test. Read [Security and privacy](SECURITY.md) before sharing changes. Only publish material you have permission to distribute.
