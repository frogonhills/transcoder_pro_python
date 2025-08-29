from pathlib import Path
from pydantic import BaseModel


class Settings(BaseModel):
	data_dir: Path = Path("data")
	input_dir: Path = Path("data/input")
	work_dir: Path = Path("data/work")
	output_dir: Path = Path("data/output")
	max_workers: int = 2

	class Config:
		arbitrary_types_allowed = True


def ensure_dirs(settings: Settings) -> None:
	settings.data_dir.mkdir(parents=True, exist_ok=True)
	settings.input_dir.mkdir(parents=True, exist_ok=True)
	settings.work_dir.mkdir(parents=True, exist_ok=True)
	settings.output_dir.mkdir(parents=True, exist_ok=True)
