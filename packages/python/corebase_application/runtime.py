"""Small native server entry point, compatible with psycopg on Windows."""

import asyncio
import sys


def loop_factory() -> asyncio.AbstractEventLoop:
    """Use a selector on Windows without changing process-global loop policy."""
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop()
    else:
        return asyncio.new_event_loop()


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the native server; also used by the local development launcher."""
    import uvicorn

    uvicorn.run(
        "corebase_application:create_application",
        factory=True,
        host=host,
        port=port,
        loop="corebase_application.runtime:loop_factory",
    )


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Run CoreBase")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
