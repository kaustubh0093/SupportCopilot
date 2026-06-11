from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def ensure_kb_index() -> None:
    from app.config import settings

    if not (Path(settings.faiss_index_path) / "index.faiss").exists():
        print(">> Building KB index (one-time)…")
        subprocess.run([sys.executable, "-m", "scripts.ingest_kb"], cwd=ROOT, check=True)


def main() -> None:
    ensure_kb_index()

    procs = []
    try:
        print(">> Starting FastAPI backend on http://localhost:8000 …")
        procs.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"],
            cwd=ROOT,
        ))
        time.sleep(2)  # give the API a moment to load the graph/embeddings

        print(">> Starting Streamlit UI on http://localhost:8501 …")
        procs.append(subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "app/ui_streamlit.py",
             "--server.port", "8501"],
            cwd=ROOT,
        ))

        # Wait until either process exits.
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n>> Shutting down…")
    finally:
        for p in procs:
            if p.poll() is None:
                if os.name == "nt":
                    p.terminate()
                else:
                    p.send_signal(signal.SIGINT)
        for p in procs:
            try:
                p.wait(timeout=10)
            except Exception:  # noqa: BLE001
                p.kill()


if __name__ == "__main__":
    main()
