"""Local entry point for Kateb."""

import os
import shutil
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    if not Path(".env").exists():
        shutil.copyfile(".env.example", ".env")
        Path(".env").chmod(0o600)
        print("Created .env for your provider keys. Restart after editing.")
    load_dotenv(".env")
    uvicorn.run("app:app", host="127.0.0.1", port=8000, access_log=False)
