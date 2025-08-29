from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, Future
from threading import Lock
from typing import Dict, Optional
from pathlib import Path

from .config import Settings
from .models import Job, JobStatus


class JobStore:
	def __init__(self, settings: Settings) -> None:
		self._settings = settings
		self._jobs: Dict[str, Job] = {}
		self._futures: Dict[str, Future] = {}
		self._lock = Lock()
		self._executor = ThreadPoolExecutor(max_workers=settings.max_workers, thread_name_prefix="transcoder")

	@property
	def settings(self) -> Settings:
		return self._settings

	def add(self, job: Job) -> None:
		with self._lock:
			self._jobs[job.job_id] = job

	def set_future(self, job_id: str, future: Future) -> None:
		with self._lock:
			self._futures[job_id] = future

	def get(self, job_id: str) -> Optional[Job]:
		with self._lock:
			return self._jobs.get(job_id)

	def all(self) -> Dict[str, Job]:
		with self._lock:
			return dict(self._jobs)

	def update_progress(self, job_id: str, progress: float, message: str = "") -> None:
		with self._lock:
			job = self._jobs.get(job_id)
			if job:
				job.progress = max(0.0, min(100.0, progress))
				if message:
					job.message = message

	def set_status(self, job_id: str, status: JobStatus, message: str = "") -> None:
		with self._lock:
			job = self._jobs.get(job_id)
			if job:
				job.status = status
				if message:
					job.message = message

	def set_error(self, job_id: str, error: str) -> None:
		with self._lock:
			job = self._jobs.get(job_id)
			if job:
				job.status = JobStatus.failed
				job.error = error
				job.message = "failed"

	def submit(self, fn, *args, **kwargs) -> Future:
		return self._executor.submit(fn, *args, **kwargs)

	def reset(self, delete_files: bool = False) -> None:
		with self._lock:
			# attempt to cancel queued jobs
			for job_id, future in list(self._futures.items()):
				if not future.done():
					future.cancel()
					job = self._jobs.get(job_id)
					if job:
						job.status = JobStatus.canceled
			self._futures.clear()
			self._jobs.clear()
		if delete_files:
			# remove outputs and work dirs
			for base in [self._settings.output_dir, self._settings.work_dir, self._settings.input_dir]:
				for p in base.glob("**/*"):
					try:
						if p.is_file():
							p.unlink(missing_ok=True)
					except Exception:
						pass
