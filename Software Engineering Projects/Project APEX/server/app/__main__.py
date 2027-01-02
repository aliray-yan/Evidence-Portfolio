import argparse
import os
import secrets

import uvicorn

from .main import create_app


def main():
    parser = argparse.ArgumentParser(description="Start the local ApexTelemetry service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--lan", action="store_true", help="Explicitly enable trusted local network access")
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1") and not args.lan:
        parser.error("A LAN host requires --lan")
    token = os.environ.get("APEX_PAIRING_TOKEN", "")
    if args.lan and not token:
        token = secrets.token_urlsafe(24)
    print(f"Dashboard/service: http://{args.host}:{args.port}")
    if args.lan:
        print("Use this computer's Wi-Fi IPv4 address on the phone.")
        print(f"Pairing token (enter in simulator): {token}")
    uvicorn.run(create_app(token=token, lan=args.lan), host=args.host, port=args.port, ws_max_size=65_536, ws_max_queue=8, log_level="warning")


if __name__ == "__main__":
    main()
