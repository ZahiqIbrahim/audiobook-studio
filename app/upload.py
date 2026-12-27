"""Resumable uploads through the channel selected in Studio."""
import io
import mimetypes
import os
import time

from googleapiclient.http import MediaIoBaseUpload, MediaInMemoryUpload

import job_control as control

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
PRIVACY_STATUS = "private"
CATEGORY_ID = "22"


def set_thumbnail(youtube, video_id, jpeg):
    media = MediaInMemoryUpload(jpeg, mimetype="image/jpeg")
    youtube.thumbnails().set(videoId=video_id, media_body=media).execute(num_retries=3)


def upload_video(youtube, file_path, title, description, tags, privacy=PRIVACY_STATUS, report=print):
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": CATEGORY_ID,
        },
        "status": {
            "privacyStatus": privacy,
        },
    }

    size = os.path.getsize(file_path)
    started = last = time.monotonic()

    class VideoStream(io.BufferedReader):
        def read(self, n=-1):
            nonlocal last
            control.check()
            now = time.monotonic()
            if now-last >= 2:
                last = now
                amount = self.tell()
                report(f"Uploading {amount/max(size,1):.1%} · {amount/(now-started)/1048576:.1f} MiB/s")
            return super().read(n)

    report(f"Uploading '{title}'…")
    with VideoStream(io.FileIO(file_path, "rb"), 1024*1024) as stream:
        media = MediaIoBaseUpload(stream, mimetype=mimetypes.guess_type(file_path)[0] or "video/mp4",
                                  chunksize=32*1024*1024, resumable=True)
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
        response = None
        while response is None:
            control.check()
            _, response = request.next_chunk(num_retries=4)
        if not response.get("id"):
            raise ValueError("YouTube did not confirm the upload.")
        return response
