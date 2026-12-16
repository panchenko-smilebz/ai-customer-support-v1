import base64
import html
import re
from email.message import EmailMessage
from html.parser import HTMLParser

import httplib2
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build

from app.config import settings

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
PROCESSED_LABEL = "ai-processed"
ESCALATED_LABEL = "needs-human"

# A request that gets no answer within this many seconds fails instead of hanging.
HTTP_TIMEOUT_SECONDS = 30
# Retries for safe requests: the client library waits longer each time and retries
# on 429 (rate limit), 5xx (server error) and dropped connections.
NUM_RETRIES = 3


class Gmail:
    """Gmail access for the support bot.

    Requests retry on temporary failures (see NUM_RETRIES). If a request still fails,
    it raises googleapiclient.errors.HttpError, or an OSError (such as TimeoutError)
    for network failures. The polling loop should catch these and try again on its
    next pass, without marking the message as processed.
    """

    def __init__(self) -> None:
        creds = Credentials(
            token=None,
            refresh_token=settings.google_refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            scopes=SCOPES,
        )
        http = AuthorizedHttp(creds, http=httplib2.Http(timeout=HTTP_TIMEOUT_SECONDS))
        self.service = build("gmail", "v1", http=http, cache_discovery=False)
        self.users = self.service.users()
        profile = self.users.getProfile(userId="me").execute(num_retries=NUM_RETRIES)
        self.address = profile["emailAddress"]
        self.label_ids = self._ensure_labels()

    def _ensure_labels(self) -> dict[str, str]:
        labels = (
            self.users.labels()
            .list(userId="me")
            .execute(num_retries=NUM_RETRIES)
            .get("labels", [])
        )
        ids = {label["name"]: label["id"] for label in labels}
        for name in (PROCESSED_LABEL, ESCALATED_LABEL):
            if name not in ids:
                label = (
                    self.users.labels()
                    .create(userId="me", body={"name": name})
                    .execute(num_retries=NUM_RETRIES)
                )
                ids[name] = label["id"]
        return ids

    def list_new_message_ids(self, max_results: int = 10) -> list[str]:
        response = (
            self.users.messages()
            .list(
                userId="me",
                q=f"in:inbox -label:{PROCESSED_LABEL}",
                maxResults=max_results,
            )
            .execute(num_retries=NUM_RETRIES)
        )
        return [message["id"] for message in response.get("messages", [])]

    def get_message(self, message_id: str) -> dict:
        return (
            self.users.messages()
            .get(userId="me", id=message_id, format="full")
            .execute(num_retries=NUM_RETRIES)
        )

    def get_thread(self, thread_id: str) -> dict:
        return (
            self.users.threads()
            .get(userId="me", id=thread_id, format="full")
            .execute(num_retries=NUM_RETRIES)
        )

    def add_label(self, message_id: str, name: str) -> None:
        self.users.messages().modify(
            userId="me", id=message_id, body={"addLabelIds": [self.label_ids[name]]}
        ).execute(num_retries=NUM_RETRIES)

    def is_escalated(self, thread: dict) -> bool:
        label_id = self.label_ids[ESCALATED_LABEL]
        return any(label_id in m.get("labelIds", []) for m in thread["messages"])

    def send_reply(self, message: dict, body: str) -> dict:
        headers = get_headers(message)
        subject = headers.get("subject", "")
        reply = EmailMessage()
        reply["To"] = headers.get("reply-to") or headers["from"]
        reply["Subject"] = (
            subject if subject.lower().startswith("re:") else f"Re: {subject}"
        )
        # Rarely, a message has no Message-ID. The reply then still joins the Gmail
        # thread through threadId, but other mail clients may show it on its own.
        message_id = headers.get("message-id")
        if message_id:
            reply["In-Reply-To"] = message_id
            reply["References"] = (
                f"{headers.get('references', '')} {message_id}".strip()
            )
        reply.set_content(body)
        raw = base64.urlsafe_b64encode(reply.as_bytes()).decode()
        # No retries here: after a timeout or a 5xx the email may already have been
        # sent, and a retry would send the customer the same reply twice.
        return (
            self.users.messages()
            .send(userId="me", body={"raw": raw, "threadId": message["threadId"]})
            .execute()
        )


def get_headers(message: dict) -> dict[str, str]:
    return {
        h["name"].lower(): h["value"] for h in message["payload"].get("headers", [])
    }


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")


def _find_part(part: dict, mime_type: str) -> str:
    """Return the decoded body of the first part of this type, searching depth first."""
    data = part.get("body", {}).get("data")
    if part.get("mimeType") == mime_type and data and not part.get("filename"):
        return _decode(data)
    for child in part.get("parts", []):
        if text := _find_part(child, mime_type):
            return text
    return ""


def get_body(message: dict) -> str:
    payload = message["payload"]
    if text := _find_part(payload, "text/plain"):
        return text
    if markup := _find_part(payload, "text/html"):
        return html_to_text(markup)
    # Gmail's snippet is a short preview with HTML entities such as &#39;.
    return html.unescape(message.get("snippet", ""))


class _HTMLText(HTMLParser):
    """Collect the visible text of an HTML email, without quoted earlier messages."""

    # Tags whose contents are dropped: code, styles and quoted replies.
    SKIP_TAGS = {"script", "style", "head", "title", "blockquote"}
    # Classes mail clients put on the block that quotes the earlier message.
    QUOTE_CLASSES = {"gmail_quote", "gmail_extra", "yahoo_quoted", "moz-cite-prefix"}
    BLOCK_TAGS = {"p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"}
    # Tags that never have a closing tag, so they must not change the nesting depth.
    VOID_TAGS = {"br", "img", "hr", "meta", "link", "input", "wbr", "col", "area"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.VOID_TAGS:
            if tag == "br" and not self.skip_depth:
                self.chunks.append("\n")
            return
        if self.skip_depth:
            self.skip_depth += 1
            return
        classes = set((dict(attrs).get("class") or "").split())
        if tag in self.SKIP_TAGS or classes & self.QUOTE_CLASSES:
            self.skip_depth = 1
        elif tag in self.BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.VOID_TAGS:
            return
        if self.skip_depth:
            self.skip_depth -= 1
        elif tag in self.BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self.chunks.append(data)


def html_to_text(markup: str) -> str:
    parser = _HTMLText()
    parser.feed(markup)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.chunks).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def has_attachments(message: dict) -> bool:
    def walk(part: dict) -> bool:
        return bool(part.get("filename")) or any(walk(p) for p in part.get("parts", []))

    return walk(message["payload"])


# The line a mail client puts above a quoted reply ends with one of these verbs,
# in English, Ukrainian, Russian, German, French, Spanish, Polish or Italian.
_WROTE = (
    r"(wrote|пише|написав|написала|написал|пишет|schrieb|a écrit|escribió"
    r"|napisał|napisała|ha scritto)"
)
# It starts with a word like "On", or with the date: "пн, 1 груд. 2026 р. ..." or
# "1 груд. 2026 р. ...". Requiring this start keeps an ordinary customer line that
# happens to end in "wrote:" from being taken for a quote.
_ATTRIBUTION = re.compile(rf"^(?:(?:On|Am|Le|El|W dniu|Il) |\S{{1,4}}\.?, |\d).*{_WROTE}:$")
# Outlook does not use an attribution line; it starts the quote with one of these.
_OUTLOOK_QUOTE = re.compile(
    r"^(-{2,} ?(Original Message|Исходное сообщение|Оригінальне повідомлення) ?-{2,}"
    r"|_{10,})$",
    re.IGNORECASE,
)


def _is_quote_start(line: str, next_line: str) -> bool:
    line = line.strip()
    if _OUTLOOK_QUOTE.match(line):
        return True
    # Gmail wraps a long attribution line, so also try it joined with the next one.
    return any(
        _ATTRIBUTION.search(candidate)
        for candidate in (line, f"{line} {next_line.strip()}")
    )


def strip_quoted(text: str) -> str:
    """Drop the quoted earlier messages that mail clients add below a reply."""
    lines = text.splitlines()
    kept = []
    for i, line in enumerate(lines):
        next_line = lines[i + 1] if i + 1 < len(lines) else ""
        if _is_quote_start(line, next_line):
            break
        if not line.startswith(">"):
            kept.append(line)
    return "\n".join(kept).strip()


def format_thread(thread: dict, own_address: str) -> str:
    """Render a Gmail thread as plain text, oldest message first."""
    first = get_headers(thread["messages"][0])
    parts = [f"Subject: {first.get('subject', '')}"]
    for message in thread["messages"]:
        sender = get_headers(message).get("from", "")
        role = (
            "Harbor & Pine support"
            if own_address.lower() in sender.lower()
            else "Customer"
        )
        parts.append(f"{role} ({sender}):\n{strip_quoted(get_body(message))}")
    return "\n\n".join(parts)
