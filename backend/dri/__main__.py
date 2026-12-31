import argparse

import uvicorn

from .main import create_app


def main():
    ap = argparse.ArgumentParser(prog="python -m dri", description="Run the DR-Intelligence server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    uvicorn.run(create_app(), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
