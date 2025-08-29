import uuid
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import Settings, ensure_dirs
from .store import JobStore
from .transcode import enqueue_transcode_from_file, enqueue_transcode_from_youtube


settings = Settings()
ensure_dirs(settings)

app = FastAPI(title="Transcoding Backend", default_response_class=JSONResponse)
app.add_middleware(
	CORSMiddleware,
	allow_origins=["*"],
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"]
)

# Serve HLS output directory
app.mount("/hls", StaticFiles(directory=str(settings.output_dir), html=False), name="hls")


class YoutubeIngest(BaseModel):
	url: str


class ResetRequest(BaseModel):
	delete_files: bool = False


# Global in-memory job store
job_store = JobStore(settings)


@app.post("/jobs/upload")
async def upload_job(file: UploadFile = File(...)):
	if not file.filename:
		raise HTTPException(status_code=400, detail="No filename provided")
	job_id = str(uuid.uuid4())
	input_path = settings.input_dir / f"{job_id}_{Path(file.filename).name}"
	with input_path.open("wb") as f:
		f.write(await file.read())
	enqueue_transcode_from_file(job_store, job_id, input_path)
	return {"job_id": job_id}


@app.post("/jobs/youtube")
async def youtube_job(body: YoutubeIngest):
	job_id = str(uuid.uuid4())
	enqueue_transcode_from_youtube(job_store, job_id, body.url)
	return {"job_id": job_id}


@app.get("/jobs/{job_id}")
async def job_status(job_id: str):
	job = job_store.get(job_id)
	if job is None:
		raise HTTPException(status_code=404, detail="Job not found")
	return job.to_dict()


@app.post("/jobs/reset")
async def reset_jobs(body: ResetRequest):
	job_store.reset(delete_files=body.delete_files)
	return {"ok": True}
