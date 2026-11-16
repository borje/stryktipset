def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="Stryktipset radgenerator")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    print(f"Öppna http://{args.host}:{args.port}")
    uvicorn.run("stryktipset.app:app", host=args.host, port=args.port, reload=args.reload)
