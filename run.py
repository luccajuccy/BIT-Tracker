import argparse

from app import app
import config


def main():
    parser = argparse.ArgumentParser(description="Run the BIT Tracker local web application.")
    parser.add_argument("--host", default=config.FLASK_HOST)
    parser.add_argument("--port", type=int, default=config.FLASK_PORT)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    print("Starting BIT Tracker")
    print(f"Local URL: http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)


if __name__ == "__main__":
    main()
