# Security and privacy

Studio is a local, single-user Windows application. Keep the server on loopback. Do not expose it through a tunnel or port forwarding.

## Local data

- The source app saves media, cache and history under `app/`. The installed app uses `Data/workspace/`.
- Both editions use `Data/` for settings, thumbnail designs and account data. Keep this folder private, including when syncing or sharing the application directory. Development builds share the project root data folder. Windows protects saved Gemini keys, imported OAuth configurations and channel tokens. History, media, account labels and thumbnails can contain personal information.
- Search and download requests go to Internet Archive. Gemini generation and Google sign-in use external services. YouTube uploads include the selected video, metadata and optional thumbnail.

## Before sharing

Publish reviewed Git contents only. Never upload a working folder, build directory, database, OAuth download, token, API key, diagnostic log or screenshot containing personal details. When reporting a problem, redact local paths, channel IDs, private links and account information.

The ignore file allows specific source paths. Review new paths before adding them. The checker uses the committed list, so commit a reviewed list change separately before adding a new file. After staging, run these commands.

```powershell
git diff --cached
python app/packaging/check_public.py
```

The checker inspects the Git index for common credential formats. It cannot detect every secret, inspect old commits or guarantee that a file is safe. Git hooks are local and do not transfer to new clones. Check your Git author email before publishing commits.

If a credential is exposed, revoke or rotate it with its provider promptly. Remove it from shared files and Git history. Never paste a live secret into an issue.
