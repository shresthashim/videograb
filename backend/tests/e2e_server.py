import tempfile
from pathlib import Path

import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app

from .fixtures import FixtureProcessor, generate_media

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="videograb-e2e-") as root:
        path = Path(root)
        media = path / "fixtures"
        generate_media(media)
        settings = Settings(temp_dir=path / "jobs", downloads_per_hour=30, analyses_per_hour=100)
        app = create_app(settings, FixtureProcessor(settings, media, step_seconds=0.65))
        uvicorn.run(app, host="127.0.0.1", port=18765, access_log=False)
