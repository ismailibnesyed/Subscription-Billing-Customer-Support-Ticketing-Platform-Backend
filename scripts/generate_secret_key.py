"""Generate a strong SECRET_KEY for local or hosted deployments.

Run:
    python -m scripts.generate_secret_key
"""

import secrets


def main() -> None:
    print("SECRET_KEY=" + secrets.token_urlsafe(64))


if __name__ == "__main__":
    main()
