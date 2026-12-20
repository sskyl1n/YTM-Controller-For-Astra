"""Authorize this Astra plugin with a running YTMD Companion Server.

Before running, enable Companion Server in YTMD and enable its authorization
window in the app's Companion Server settings.
"""

import argparse

from src.ytmd import YTMDClient


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=None, help="Companion API base URL (default http://127.0.0.1:9863)")
    args = parser.parse_args()
    client = YTMDClient(base_url=args.url)
    print(f"Requesting authorization from {client.base_url} …")
    print("Approve the Astra YouTube Music Desktop request in the YTMD window.")
    client.request_authorization()
    print("Authorized. The token was saved to the operating-system credential store.")


if __name__ == "__main__":
    main()
