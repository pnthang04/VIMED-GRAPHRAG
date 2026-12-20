import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
load_dotenv(ROOT / ".env")
os.environ.pop("DEBUG", None)

uvicorn.run(
    "server:app",
    host=os.getenv("FRONTEND_HOST", "127.0.0.1"),
    port=int(os.getenv("FRONTEND_PORT", "8510")),
)
