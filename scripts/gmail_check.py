import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.gmail import PROCESSED_LABEL, Gmail, get_body, get_headers


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the Gmail connection.")
    parser.add_argument(
        "--send",
        action="store_true",
        help="actually send a test reply (default: read only)",
    )
    args = parser.parse_args()

    gmail = Gmail()
    print("Connected as", gmail.address)

    message_ids = gmail.list_new_message_ids(max_results=1)
    if not message_ids:
        print("No unprocessed messages in the inbox.")
        return

    message = gmail.get_message(message_ids[0])
    headers = get_headers(message)
    print(headers.get("from"), "|", headers.get("subject"))
    print(get_body(message)[:500])

    if args.send:
        gmail.send_reply(message, "Thanks, we received your email.")
        gmail.add_label(message["id"], PROCESSED_LABEL)
        print("Reply sent and message marked as processed")
    else:
        print("\n(read-only run; pass --send to send a test reply)")


if __name__ == "__main__":
    main()
