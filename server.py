import os
import re
import uuid
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
import yt_dlp

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DOWNLOAD_DIR = "descargas_temp"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


class DownloadRequest(BaseModel):
    query_or_url: str


def limpiar_archivo(path: str):
    if os.path.exists(path):
        try:
            os.remove(path)
        except Exception:
            pass


@app.get("/api/search")
def buscar_canciones(q: str):
    if not q.strip():
        return []
    ydl_opts = {
        "quiet": True,
        "extract_flat": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch10:{q}", download=False)
        resultados = []
        for entry in info.get("entries", []):
            vid = entry.get("id")
            resultados.append({
                "id": vid,
                "title": entry.get("title"),
                "artist": entry.get("uploader") or "Desconocido",
                "url": entry.get("url") or f"https://www.youtube.com/watch?v={vid}",
                "duration": entry.get("duration_string") or "—",
                "cover": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg" if vid else "",
            })
        return resultados


@app.post("/api/download")
def descargar_mp3(req: DownloadRequest, background_tasks: BackgroundTasks):
    target = req.query_or_url.strip()
    if not target:
        raise HTTPException(status_code=400, detail="Enlace o búsqueda vacía")

    if not target.startswith(("http://", "https://")):
        target = f"ytsearch1:{target}"

    file_id = str(uuid.uuid4())[:8]
    out_template = os.path.join(DOWNLOAD_DIR, f"{file_id}_%(title)s.%(ext)s")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target, download=True)
            if "entries" in info:
                info = info["entries"][0]
            raw_title = info.get("title", "cancion")
            safe_title = re.sub(r'[\\/*?:"<>|]', "", raw_title).strip() or "cancion"

        mp3_file = None
        for f in os.listdir(DOWNLOAD_DIR):
            if f.startswith(file_id) and f.endswith(".mp3"):
                mp3_file = os.path.join(DOWNLOAD_DIR, f)
                break

        if not mp3_file or not os.path.exists(mp3_file):
            raise HTTPException(status_code=500, detail="No se pudo generar el archivo MP3")

        background_tasks.add_task(limpiar_archivo, mp3_file)

        return FileResponse(
            path=mp3_file,
            media_type="audio/mpeg",
            filename=f"{safe_title}.mp3",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
