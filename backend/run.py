"""Start the SatQual Flask backend on http://127.0.0.1:5000 (localhost only, debug off, no reloader).

The reloader is disabled so background campaign jobs are never started twice.
"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.getenv("SATQUAL_HOST", "127.0.0.1")
    port = int(os.getenv("SATQUAL_PORT", "5000"))
    app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)
