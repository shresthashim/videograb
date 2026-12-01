import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "backend.app.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
        workers=1, proxy_headers=False, access_log=False, server_header=False,
        timeout_graceful_shutdown=10, timeout_keep_alive=5, limit_concurrency=96,
    )
