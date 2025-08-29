from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, Any


class JobStatus(str, Enum):
	queued = "queued"
	running = "running"
	completed = "completed"
	failed = "failed"
	canceled = "canceled"


@dataclass
class Job:
	job_id: str
	status: JobStatus = JobStatus.queued
	progress: float = 0.0  # 0..100
	message: str = ""
	input_path: Optional[Path] = None
	output_dir: Optional[Path] = None
	work_dir: Optional[Path] = None
	metadata: Dict[str, Any] = field(default_factory=dict)
	error: Optional[str] = None

	def to_dict(self) -> Dict[str, Any]:
		return {
			"job_id": self.job_id,
			"status": self.status,
			"progress": round(self.progress, 2),
			"message": self.message,
			"input_path": str(self.input_path) if self.input_path else None,
			"output_dir": str(self.output_dir) if self.output_dir else None,
			"work_dir": str(self.work_dir) if self.work_dir else None,
			"metadata": self.metadata,
			"error": self.error,
		}
