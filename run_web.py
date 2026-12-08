"""Start the lightweight FastAPI web UI locally or on Railway."""
from __future__ import annotations

import os

import uvicorn


if __name__ == "__main__":
    uvicorn.run(
        "web_api:app",
        host=os.getenv("WEB_HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", os.getenv("WEB_PORT", "8503"))),
        reload=False,
        access_log=True,
    )
