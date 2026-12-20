from pathlib import Path
from fastapi import FastAPI
from chainlit.utils import mount_chainlit

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="ViMed")
mount_chainlit(app=app, target=str(ROOT / "app.py"), path="/")
