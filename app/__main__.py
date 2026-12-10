"""Portable startup command: python -m app (loads .env, honors PORT)."""

from dotenv import load_dotenv
import uvicorn

from app.config import Settings


def main() -> None:
    load_dotenv(encoding="utf-8-sig")
    settings = Settings.from_env()
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, workers=1)


if __name__ == "__main__":
    main()
