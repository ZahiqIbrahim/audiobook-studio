# Audiobook Studio

Turn a LibriVox recording or local audio into MP4 videos on Windows. Choose a background, design a thumbnail, and export locally or upload to a YouTube channel. Studio splits long recordings into numbered parts of up to 11 hours each.

| I want to… | Start here |
| --- | --- |
| Run Studio on Windows | [1. Install and launch](#1-install-and-launch) |
| Download a book or make a local video | [2. Make your first video](#2-make-your-first-video) |
| Set up a new Google account for uploads | [3. Create a Google Cloud project](#3-create-a-google-cloud-project) |
| Fix Google access blocked or add a tester | [4. Configure consent and test users](#4-configure-consent-and-test-users) |
| Download and import the Google JSON file | [5. Create a desktop OAuth client](#5-create-a-desktop-oauth-client) |
| Add or switch YouTube channels | [6. Connect a YouTube channel](#6-connect-a-youtube-channel) |
| Generate a title, description and tags | [7. Add a Gemini API key](#7-add-a-gemini-api-key) |
| Automate the full process | [8. Run a private test upload](#8-run-a-private-test-upload) |

> [!IMPORTANT]
> **Auto-upload is on and visibility is Public by default.** Turn off **Auto-upload** for a local export. For your first upload, choose **Private** and check the selected channel before clicking **Create & upload**.

## 1. Install and launch

### Download the source

1. Open the [repository](https://github.com/ZahiqIbrahim/audiobook-studio) and click **Code → Download ZIP**.
2. Right-click the ZIP in File Explorer and choose **Extract All**. Open the extracted folder containing `start.bat`, `build.bat` and `app`.
3. Keep the folder somewhere you can write files and have room for books, cached backgrounds and exported videos.

### Install the Windows tools

1. Install [Python 3.14 for Windows](https://www.python.org/downloads/windows/). Choose the 64-bit Windows installer, include Tcl/Tk and pip, and enable **Add python.exe to PATH** if offered.
2. Open PowerShell and install [FFmpeg](https://www.gyan.dev/ffmpeg/builds/) with Windows Package Manager.

   ```powershell
   winget install --id Gyan.FFmpeg --exact
   ```

   If you do not have WinGet, extract the Windows full build from the FFmpeg link above. Add the folder containing `ffmpeg.exe` and `ffprobe.exe` to your user **Path** under **Edit environment variables for your account**.

3. Close PowerShell. Open the extracted project folder in File Explorer, type `powershell` in the address bar and press Enter. Check that these commands print versions.

   ```powershell
   python --version
   ffmpeg -version
   ffprobe -version
   ```

4. Run these two commands in that same window. The first creates an isolated Python environment. The second installs Studio's dependencies.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r app\requirements.txt
   ```

5. Double-click **start.bat**. Your browser should open a local address beginning with `http://127.0.0.1:`. If it doesn't, copy the full address printed in the console into your browser. Keep the console open until your work finishes.

Use **start.bat** each time you return. **build.bat** is for developers who have configured the [Windows packaging tools](app/packaging/README.md). If you already have a separately built Windows installer or portable package, launch **Audiobook Studio.exe** and continue below.

## 2. Make your first video

No Google account or Gemini key is needed for downloads or local exports.

1. Under **YouTube**, turn **Auto-upload** off.
2. In **LibriVox**, search by title or author. Choose **Newest** or **Popular** and select a recording. Use the page arrows or show 10, 25 or 50 results at a time.
3. Choose your next step. For a video, complete steps 4?7 before clicking **Create**.
   - **Download** saves the MP3 chapters without creating or uploading a video. Click **Books** to see chapter counts and open a book folder. Completed downloads are marked done. **Mark undone** clears that status.
   - **Create** downloads the chapters automatically as part of making a video. You can skip the separate download step. Studio reuses valid chapters already on disk.
   - **Local audio** lets you pick files on your PC instead of using LibriVox.
4. For a video, go to **Export → Background** and click the folder button to choose a video file. Studio copies selected videos to `Data/workspace/input/`. You can also drop videos there in File Explorer. Studio refreshes the list while idle and prepares new backgrounds for your chosen quality. The packaged edition keeps Midnight available alongside your own videos.
5. Choose a resolution and quality. **720p Compact** keeps motion while reducing size. **Smallest** uses the first frame as a still image and 48 kb/s mono audio. Check that the first frame looks good.
6. Set **Part limit** in minutes, up to **660**. Expand the estimated part count to preview names and durations. Multiple parts get **Part 1**, **Part 2** and so on.
7. Check **Book title** and **Author**. Use **Cover** or **Design** to customize the thumbnail. Review **Video details**, then click **Create**.
8. Watch **Activity** for completion. Open **Exports** and click **Play** or **Show file**. Use **History** to review completed work.

The library uses Internet Archive to find and download LibriVox recordings. Check that you have permission to publish the recording, artwork and background before uploading.

## 3. Create a Google Cloud project

Skip sections 3–6 if you only want local files. For YouTube, the Google account managing the Cloud project can be different from the account that owns the channel.

1. Sign in to the [Google Cloud console](https://console.cloud.google.com/) with the account you want to manage the project. Check the profile picture in the top-right corner if you have several accounts.
2. Open the project selector at the top, choose **New project**, enter a name such as **Audiobook Studio**, and click **Create**.
3. When creation finishes, select that project. Note its **project ID** so you can recognize it in Studio later.
4. Open [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com). Check the project selector again, then click **Enable**. If the page offers **Manage**, the API is already enabled.
5. Keep this same project selected through the next two sections. See Google's [YouTube API setup guide](https://developers.google.com/youtube/v3/getting-started) for additional details.

## 4. Configure consent and test users

These steps use **External → Testing** so that you can connect channels belonging to different Google sign-ins. If you see a **Personal** option, Google limits that mode to the project creator and does not allow switching its audience later. See [Google's audience settings](https://support.google.com/cloud/answer/15549945?hl=en).

### Set up the consent screen

1. Open [Google Auth Platform → Branding](https://console.cloud.google.com/auth/branding). Click **Get started** if prompted. If the project already has a consent screen, review the existing settings.
2. Enter an app name you will recognize during sign-in, such as **Audiobook Studio**, and select a **User support email**.
3. Choose **External** for the audience. Enter a contact email you monitor, review the Google policy and complete the wizard.
4. Open [Audience](https://console.cloud.google.com/auth/audience) and check that the publishing status is **Testing**. You can leave it in Testing for this walkthrough.

### Add every Google sign-in you will use

1. On **Audience**, scroll to **Test users** and click **Add users**.
2. Enter the Google sign-in email for the YouTube channel. Include your own address if you will sign in with it. For another channel under a different Google login, add that email too.
3. Click **Save** and confirm the addresses appear in the list. Use the email you actually sign in with, even if the channel has a different public name or handle.

### Add the YouTube permissions

1. Open [Data Access](https://console.cloud.google.com/auth/scopes) and click **Add or remove scopes**.
2. Search for YouTube Data API v3. Select the two scopes below. If necessary, paste the full scope URLs in the manual entry area.

   | Scope | Why Studio requests it |
   | --- | --- |
   | `https://www.googleapis.com/auth/youtube.readonly` | Identify and verify the selected channel |
   | `https://www.googleapis.com/auth/youtube.upload` | Upload videos and set their thumbnails |

3. Click **Update**, then **Save**. If the scopes are missing, check that the YouTube API is enabled in this project. See [Google's consent screen guide](https://developers.google.com/workspace/guides/configure-oauth-consent).

## 5. Create a desktop OAuth client

1. Open [Google Auth Platform → Clients](https://console.cloud.google.com/auth/clients) and click **Create client**.
2. Set **Application type** to **Desktop app**. Name it **Audiobook Studio Windows**, then click **Create**. Studio handles the local callback automatically.
3. Click **Download JSON** in the creation dialog. Save the file somewhere private outside the repository. If you no longer have the download and Google no longer offers it, create a new desktop client and save its JSON immediately.
4. In Audiobook Studio, go to **YouTube → Google project → JSON**. Choose the downloaded file. You do not need to rename it or edit any code.
5. Confirm the expected project ID appears in **Google project**. You can import another project's file later using the same button.

This file identifies the desktop app. The next step authorizes a specific channel. See Google's [desktop OAuth instructions](https://developers.google.com/identity/protocols/oauth2/native-app).

## 6. Connect a YouTube channel

1. Confirm you can open [YouTube Studio](https://studio.youtube.com/) with the channel you intend to use. For videos longer than 15 minutes or custom thumbnails, check [channel feature eligibility and phone verification](https://support.google.com/youtube/answer/9722880?hl=en).
2. In Audiobook Studio, select **Google project**, then click **+** beside **Channel**.
3. In the Google window, choose an account from your test-user list. If Google offers several channels, choose the intended one. Check the app name and permissions. Continue only if you recognize your own project and trust the app.
4. Grant both requested YouTube permissions. Return to Studio and confirm the channel name or handle in **Channel**.
5. To connect another account, add its sign-in email to **Test users** first, then click **+** again. Select the destination from the dropdown before each job. The **−** button removes a saved connection from Studio.

Channel lists belong to the selected Cloud project. If you switch projects, connect the channel under that project too.

## 7. Add a Gemini API key

Gemini can draft the **Video title**, **Description** and **Tags**. The YouTube OAuth JSON and the Gemini API key are separate credentials.

1. Open [Google AI Studio → API keys](https://aistudio.google.com/apikey), sign in and complete any first-time prompts.
2. Use an existing Gemini key or click **Create API key**. Choose a project you control. If your Cloud project is missing, open **Projects → Import projects**, find it by name or ID, import it, then return to **API keys**.
3. Copy the key. Check [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and your project's limits before use. Free access depends on the model and project.
4. In Audiobook Studio, find **Video details**. Click the **key icon** beside **Gemini**, paste the key in **Gemini API key**, then click **Save key**.
5. Select a LibriVox recording and click **Gemini** to test. Review the three generated fields. Saving the key alone does not test it.

Selecting a book does not call Gemini. For a LibriVox **Create & upload** job, Studio requests suggestions for fields you haven't edited if you haven't already generated the details. This can proceed directly to upload. To review first, click **Gemini** manually. To skip Gemini, manually edit **all three** fields before starting. For local audio, use the Gemini button if you want suggestions.

> [!NOTE]
> If the key prompt appears during **Create & upload**, clicking **Save key** resumes that job automatically. To review the details before uploading, cancel the prompt, set the key with the key icon and click **Gemini** separately.

For LibriVox, generation sends the recording title and creator from the catalog to Google. For local audio, enter the book name under **Video title** before clicking **Gemini**. Studio encrypts saved keys for the current Windows user. Reopen the key icon to replace or remove a saved key. Advanced users can set `GEMINI_API_KEY` before launching instead. A key saved in the interface takes priority. See [Google's API key guide](https://ai.google.dev/gemini-api/docs/api-key).

## 8. Run a private test upload

1. Select a short recording that you have permission to upload. Choose a background and review the thumbnail, title, description and tags.
2. Turn on **Auto-upload**. Confirm the **Google project** and **Channel**. Set **Visibility → Private**. Leave **Recycle export after upload** off so you keep the test file.
3. Click **Create & upload** once. Studio downloads any missing chapters, renders the MP4 parts and uploads them to the selected channel. Keep Studio open and the PC awake.
4. Watch **Activity** for the video link and any thumbnail warnings. Open [YouTube Studio → Content](https://studio.youtube.com/) on the selected channel. Check the visibility, audio, thumbnail and part order after YouTube finishes processing.
5. For future jobs, choose **Private**, **Unlisted** or **Public** deliberately. To send an existing video without rendering it again, use **Upload** and confirm the destination.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| **403 access_denied** or “app has not completed the Google verification process” | Compare Studio's project ID with the Cloud project. Open **Audience → Test users**, add the exact Google sign-in email, save and retry **+** with that account. If you created a new project, import its new JSON. A managed account may also have administrator restrictions. |
| No **Test users** section | Check the project's audience and publishing status. For a Personal project that needs other logins, create a new External project and repeat sections 3–6. |
| Studio rejects the JSON | Download a **Desktop app** OAuth client JSON. A web client, service account file or Gemini API key cannot be used for this step. |
| Channel missing or login expired | Select the matching project and reconnect with **+**. For External projects in Testing, [Google's seven-day authorization expiry](https://support.google.com/cloud/answer/15549945?hl=en) applies to these YouTube permissions. |
| Gemini asks for a key during upload | Save a key, or cancel and manually edit the video title, description and tags. For local export, switch off Auto-upload. |
| Gemini reports a quota error | Check the key's project and usage in AI Studio. Wait for available quota or enter metadata manually. |
| No background is listed | Use the folder button beside **Background** to choose a video. The source download does not include personal media. |
| FFmpeg or Python is missing | Reopen PowerShell after installation, run the version checks in section 1 and confirm the virtual environment was created beside `start.bat`. |

## How Studio speeds up exports

Studio processes verified chapters while later downloads finish. It can copy a compatible single AAC-LC track directly when it fits the part limit and quality settings. Other recordings use up to four parallel audio encoders. Studio caches short background loops by file, resolution and quality, using NVIDIA encoding when available and CPU encoding as a fallback.

## Data and development

The source edition saves books in `app/books/` and exports in `app/final/`. The packaged app saves media and history under `Data/workspace/`. Settings, templates and Windows-protected credentials live in `Data/` beside the standalone EXE or at the project root for development builds. Keep that folder private and writable.

If upgrading from a version that used `%LOCALAPPDATA%\AudiobookStudio`, close Studio and back up the old folder first. Copy its contents into an empty `Data/` folder before launching. Existing history entries may still refer to the old location. Use **Books** and **Exports** to find moved files.

Run `python app/packaging/test_pipeline.py -v` from the repository root with the dependencies and FFmpeg installed to check the rendering pipeline offline.

Keep credentials, account databases, logs and media out of commits and support requests. Read [Security and privacy](SECURITY.md) before sharing files. See [Windows builds](app/packaging/README.md) for packaging and testing.
