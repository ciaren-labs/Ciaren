"""Request options shared by the synchronous and asynchronous clients."""

from datetime import datetime


def supplied(**values: str | int | None) -> dict[str, str | int]:
    """Omit unspecified query parameters while preserving explicit zeroes."""
    return {key: value for key, value in values.items() if value is not None}


def revision_guard(revision: str | datetime | None) -> dict[str, str]:
    if revision is None:
        return {}
    return {"expected_revision": revision.isoformat() if isinstance(revision, datetime) else revision}


def transformation_filter(include_ml: bool, category: str | None) -> dict[str, str | int]:
    if not include_ml and category == "ml":
        raise ValueError("category='ml' conflicts with include_ml=False")
    return supplied(category=category if include_ml else "etl")


def trigger_headers(secret: str | None, key: str | None) -> dict[str, str]:
    if secret is None:
        raise ValueError("webhook_secret is required to call trigger(). Pass it when constructing the client.")
    headers = {"X-Ciaren-Secret": secret}
    if key is not None:
        if not key.strip() or len(key) > 255:
            raise ValueError("idempotency_key must be nonblank and at most 255 characters")
        headers["Idempotency-Key"] = key
    return headers
