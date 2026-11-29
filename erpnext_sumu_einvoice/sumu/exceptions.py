# -*- coding: utf-8 -*-
DEFAULT_ERROR_CODES = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHORIZED_ERROR",
    403: "FORBIDDEN_ERROR",
    404: "NOT_FOUND_ERROR",
    409: "CONFLICT_ERROR",
    429: "RATE_LIMITED",
    502: "UPSTREAM_ERROR",
}
RETRYABLE_STATUS_CODES = (0, 429, 500, 502, 503, 504)


class SumuApiError(Exception):
    def __init__(self, status_code, error_code=None, message=None, details=None, request_id=None, retry_after=None):
        self.status_code = status_code
        self.error_code = error_code or DEFAULT_ERROR_CODES.get(
            status_code, "SERVER_ERROR" if status_code >= 500 else "HTTP_%s" % status_code
        )
        self.message = message or "SUMU API request failed"
        self.details = [d for d in details if isinstance(d, dict)] if isinstance(details, list) else []
        self.request_id = request_id
        self.retry_after = retry_after
        super().__init__(f"[{status_code} {self.error_code}] {self.message}")

    @classmethod
    def from_response(cls, response):
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        retry_after = None
        try:
            retry_after = int(response.headers.get("Retry-After") or 0) or None
        except (TypeError, ValueError):
            retry_after = None
        return cls(
            status_code=response.status_code,
            error_code=payload.get("error_code"),
            message=payload.get("message"),
            details=payload.get("details"),
            request_id=payload.get("request_id"),
            retry_after=retry_after,
        )

    @property
    def is_retryable(self):
        return self.status_code in RETRYABLE_STATUS_CODES

    @property
    def is_rate_limited(self):
        return self.status_code == 429

    @property
    def is_validation_failure(self):
        return self.status_code == 400

    @property
    def is_auth_error(self):
        return self.status_code == 401

    @property
    def is_plan_error(self):
        return self.status_code == 403 and self.error_code in (
            "SUBSCRIPTION_REQUIRED",
            "PLAN_LIMIT_REACHED",
            "SENDING_LIMIT_REACHED",
        )

    @property
    def is_schematron(self):
        """A business-rule failure: SUMU kept a draft that holds the invoice number."""
        if self.status_code != 400:
            return False
        for issue in self.details:
            if issue.get("rule_id") or issue.get("location") or "document" in str(issue.get("path", "")).lower():
                return True
        return "schematron" in (self.message or "").lower()

    def conflict_kind(self):
        """409 means three different things; SUMU tells them apart only in the message."""
        if self.status_code != 409:
            return None
        text = " ".join([self.message or ""] + [str(d.get("message", "")) for d in self.details]).lower()
        if "progress" in text or "retry" in text and "shortly" in text:
            return "in_progress"
        if "different request" in text or "different body" in text or "reused" in text:
            return "key_mismatch"
        if "invoice number" in text or "already" in text or "duplicate" in text:
            return "number_used"
        return "other"

    def user_message(self):
        """One readable message: what happened and what to do."""
        base = self.details_as_text()
        if self.status_code == 0:
            return "SUMU could not be reached ({0}). Nothing was sent; it will be retried.".format(self.message)
        if self.status_code == 401:
            return "SUMU rejected the API key. Check the key and the environment (sandbox or live) on the Company."
        if self.status_code == 403:
            return "SUMU refused the request: {0}".format(base)
        if self.status_code == 404:
            return "SUMU could not find it: {0}".format(base)
        if self.status_code == 429:
            return "Too many requests to SUMU. Try again in a minute."
        if self.status_code >= 500:
            return "SUMU is temporarily unavailable ({0}). Nothing was lost; it will be retried.".format(
                self.status_code
            )
        return base

    def details_as_text(self):
        if not self.details:
            return self.message
        if len(self.details) == 1 and self.details[0].get("message") == self.message:
            return self.message
        lines = [self.message]
        for issue in self.details:
            code = issue.get("code", "")
            msg = issue.get("message", "")
            path = issue.get("path")
            if path and isinstance(path, list):
                field_path = ".".join(str(p) for p in path if str(p) != "body")
                lines.append(f"- {field_path}: {msg}".strip())
            elif issue.get("rule_id"):
                lines.append(f"- [{issue['rule_id']}] {msg}".strip())
            else:
                lines.append(f"- {msg}".strip() if msg else f"- {code}".strip())
        return "\n".join(lines)