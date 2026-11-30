import os
import re
import uuid
import asyncio
from pathlib import Path
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
import yt_dlp

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = BASE_DIR / "downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Music MP3 Studio")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SearchRequest(BaseModel):
    query: str
    limit: int = 8


class DownloadRequest(BaseModel):
    url: str
    quality: str = "192"


def _cleanup_file(path: Path):
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass


@app.get("/")
def serve_index():
    index_path = BASE_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="index.html not found")
    return FileResponse(index_path, media_type="text/html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/search")
def search_tracks(req: SearchRequest):
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="La búsqueda está vacía")

    search_query = query if query.startswith(("http://", "https://")) else f"ytsearch{min(max(req.limit, 1), 15)}:{query}"
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(search_query, download=False)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al buscar: {str(e)}")

    entries = info.get("entries", [info]) if info else []
    results = []
    for entry in entries:
        if not entry:
            continue
        video_id = entry.get("id", "")
        url = entry.get("url") or entry.get("webpage_url")
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={video_id}"
        elif not url and video_id:
            url = f"https://www.youtube.com/watch?v={video_id}"

        thumbs = entry.get("thumbnails") or []
        thumbnail = entry.get("thumbnail") or (thumbs[-1].get("url") if thumbs else "")

        results.append({
            "id": video_id,
            "title": entry.get("title", "Sin título"),
            "uploader": entry.get("uploader") or entry.get("channel") or "Desconocido",
            "duration": entry.get("duration"),
            "url": url,
            "thumbnail": thumbnail,
        })

    return {"results": results}


@app.post("/api/download")
def download_mp3(req: DownloadRequest, background_tasks: BackgroundTasks):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL no válida")

    quality = req.quality if req.quality in {"128", "192", "256", "320"} else "192"
    job_id = uuid.uuid4().hex
    out_template = str(DOWNLOAD_DIR / f"{job_id}.%(ext)s")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": quality,
            }
        ],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            raw_title = info.get("title", "audio")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al descargar o convertir: {str(e)}")

    mp3_path = DOWNLOAD_DIR / f"{job_id}.mp3"
    if not mp3_path.exists():
        matches = list(DOWNLOAD_DIR.glob(f"{job_id}.*"))
        if not matches:
            raise HTTPException(status_code=500, detail="No se generó el archivo MP3")
        mp3_path = matches[0]

    safe_title = re.sub(r'[\\/*?:"<>|]', "", raw_title).strip() or "audio"
    filename = f"{safe_title}.mp3"

    background_tasks.add_task(_cleanup_file, mp3_path)
    return FileResponse(
        path=mp3_path,
        media_type="audio/mpeg",
        filename=filename,
    )


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("server:app", host="0.0.0.0", port=port)
