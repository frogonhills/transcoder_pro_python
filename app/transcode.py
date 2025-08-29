from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional, List, Dict, Any

import yt_dlp

from .config import Settings
from .models import Job, JobStatus
from .store import JobStore


FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def _probe_duration_seconds(path: Path) -> Optional[float]:
	try:
		cmd = [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)]
		out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True).strip()
		return float(out)
	except Exception:
		return None


def _probe_video_resolution(path: Path) -> Optional[tuple[int, int]]:
	try:
		cmd = [FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", str(path)]
		out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True).strip()
		if 'x' in out:
			w, h = out.split('x')
			return int(w), int(h)
	except Exception:
		return None
	return None


def _compute_width_for_height(orig_w: int, orig_h: int, target_h: int) -> int:
	width = int(round((orig_w * target_h) / orig_h))
	# make width divisible by 2
	if width % 2 != 0:
		width += 1
	return width


def _write_master_playlist(output_dir: Path, variants: List[Dict[str, Any]]) -> None:
	master_path = output_dir / "index.m3u8"
	lines = [
		"#EXTM3U",
		"#EXT-X-VERSION:3",
	]
	for v in variants:
		bandwidth = v.get("bandwidth", 0)
		resolution = v.get("resolution", "")
		name = v["name"]
		lines.append(f"#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={resolution}")
		lines.append(f"{name}.m3u8")
	with master_path.open("w", encoding="utf-8") as f:
		f.write("\n".join(lines) + "\n")


def _run_ffmpeg_variant(input_path: Path, output_dir: Path, name: str, height: int, v_bitrate: str, a_bitrate: str, maxrate: Optional[str], bufsize: Optional[str]) -> None:
	output_dir.mkdir(parents=True, exist_ok=True)
	segment_pattern = output_dir / f"{name}_%03d.ts"
	playlist_path = output_dir / f"{name}.m3u8"
	cmd = [
		FFMPEG,
		"-y",
		"-i", str(input_path),
		"-vf", f"scale=-2:{height}",
		"-c:v", "h264",
		"-preset", "veryfast",
		"-g", "48",
		"-sc_threshold", "0",
		"-r", "24",
		"-b:v", v_bitrate,
	]
	if maxrate:
		cmd += ["-maxrate", maxrate]
	if bufsize:
		cmd += ["-bufsize", bufsize]
	cmd += [
		"-c:a", "aac",
		"-b:a", a_bitrate,
		"-hls_time", "6",
		"-hls_playlist_type", "vod",
		"-hls_segment_filename", str(segment_pattern),
		str(playlist_path),
	]
	process = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
	if process.returncode != 0:
		raise RuntimeError(f"ffmpeg variant {name} failed: {process.stderr[-500:]}\n")


def _run_ffmpeg_to_hls_ladder(input_path: Path, output_dir: Path, store: JobStore, job_id: str) -> None:
	output_dir.mkdir(parents=True, exist_ok=True)
	store.set_status(job_id, JobStatus.running, "transcoding")

	orig_res = _probe_video_resolution(input_path)
	# Define variants
	ladder = [
		{"name": "360p", "height": 360, "v_bitrate": "800k", "a_bitrate": "96k", "maxrate": "856k", "bufsize": "1200k", "bandwidth": 1000000},
		{"name": "480p", "height": 480, "v_bitrate": "1400k", "a_bitrate": "128k", "maxrate": "1498k", "bufsize": "2100k", "bandwidth": 1700000},
		{"name": "720p", "height": 720, "v_bitrate": "3000k", "a_bitrate": "128k", "maxrate": "3210k", "bufsize": "4500k", "bandwidth": 3500000},
		{"name": "1080p", "height": 1080, "v_bitrate": "5000k", "a_bitrate": "192k", "maxrate": "5350k", "bufsize": "7500k", "bandwidth": 6000000},
	]

	# If source is lower than a target, you may skip higher variants
	if orig_res is not None:
		_, src_h = orig_res
		ladder = [v for v in ladder if v["height"] <= src_h + 8] or [ladder[0]]

	total = len(ladder)
	for idx, v in enumerate(ladder, start=1):
		store.update_progress(job_id, (idx - 1) / total * 100.0, f"transcoding {v['name']}")
		_run_ffmpeg_variant(
			input_path=input_path,
			output_dir=output_dir,
			name=v["name"],
			height=v["height"],
			v_bitrate=v["v_bitrate"],
			a_bitrate=v["a_bitrate"],
			maxrate=v.get("maxrate"),
			bufsize=v.get("bufsize"),
		)
		# Compute resolution string for master
		if orig_res is not None:
			w_src, h_src = orig_res
			w_new = _compute_width_for_height(w_src, h_src, v["height"])
			v["resolution"] = f"{w_new}x{v['height']}"
		else:
			v["resolution"] = f"{v['height']}p"

	_write_master_playlist(output_dir, ladder)
	store.update_progress(job_id, 100.0, "completed")
	store.set_status(job_id, JobStatus.completed, "completed")


def _download_youtube(url: str, work_dir: Path) -> Path:
	work_dir.mkdir(parents=True, exist_ok=True)
	output_template = str(work_dir / "%(title)s.%(ext)s")
	ydl_opts = {
		"outtmpl": output_template,
		"quiet": True,
		"noprogress": True,
		"retries": 5,
	}
	with yt_dlp.YoutubeDL(ydl_opts) as ydl:
		info = ydl.extract_info(url, download=True)
		downloaded = ydl.prepare_filename(info)
		return Path(downloaded)


def _transcode_job_file(store: JobStore, job: Job) -> None:
	try:
		store.set_status(job.job_id, JobStatus.running, "preparing")
		input_path = job.input_path
		assert input_path is not None
		_output_dir = job.output_dir
		assert _output_dir is not None
		_run_ffmpeg_to_hls_ladder(input_path, _output_dir, store, job.job_id)
	except Exception as e:
		store.set_error(job.job_id, str(e))


def _transcode_job_youtube(store: JobStore, job: Job, url: str) -> None:
	try:
		store.set_status(job.job_id, JobStatus.running, "downloading")
		work_dir = job.work_dir or store.settings.work_dir / job.job_id
		job.work_dir = work_dir
		input_path = _download_youtube(url, work_dir)
		job.input_path = input_path
		_run_ffmpeg_to_hls_ladder(input_path, job.output_dir, store, job.job_id)
	except Exception as e:
		store.set_error(job.job_id, str(e))


def enqueue_transcode_from_file(store: JobStore, job_id: str, input_path: Path) -> None:
	job = Job(
		job_id=job_id,
		status=JobStatus.queued,
		progress=0.0,
		input_path=input_path,
		output_dir=store.settings.output_dir / job_id,
	)
	store.add(job)
	future = store.submit(_transcode_job_file, store, job)
	store.set_future(job_id, future)


def enqueue_transcode_from_youtube(store: JobStore, job_id: str, url: str) -> None:
	job = Job(
		job_id=job_id,
		status=JobStatus.queued,
		progress=0.0,
		output_dir=store.settings.output_dir / job_id,
		work_dir=store.settings.work_dir / job_id,
		metadata={"source": "youtube", "url": url},
	)
	store.add(job)
	future = store.submit(_transcode_job_youtube, store, job, url)
	store.set_future(job_id, future)
