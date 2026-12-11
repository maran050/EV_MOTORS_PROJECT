import argparse
import uvicorn

from app.config import HOST, PORT
from database.seed import ensure_db_ready, reset_database


def main():
    parser = argparse.ArgumentParser(description="EV MOTORS Vulnerable Training Lab Runner")
    parser.add_argument("--reset-db", action="store_true", help="Reset SQLite database to clean seed state")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    if args.reset_db:
        reset_database()
        print("Vulnerable database reset to initial state.")
        return

    ensure_db_ready()
    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
