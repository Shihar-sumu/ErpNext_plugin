# -*- coding: utf-8 -*-
import logging

import requests

from .exceptions import SumuApiError

_logger = logging.getLogger(__name__)

LIVE_BASE_URL = "https://api.joinsumu.com/v1/api"
SANDBOX_BASE_URL = "https://sandbox.api.joinsumu.com/v1/api"
DEFAULT_TIMEOUT = 30


class SumuResponse(dict):
    """A 2xx answer: the ``data`` object plus what SUMU says around it.

    Behaves like the ``data`` dict (so existing callers keep working) and also carries
    ``http_status``, ``message``, ``warnings`` and ``request_id``. ``status`` is ``data.status``
    (``queued`` / ``draft`` / ...).
    """

    def __init__(self, data=None, http_status=200, message=None, warnings=None, request_id=None):
        super().__init__(data if isinstance(data, dict) else {})
        self.http_status = http_status
        self.message = message
        self.request_id = request_id
        raw_warnings = warnings if warnings is not None else self.get("warnings")
        self.warnings = [w for w in (raw_warnings or []) if isinstance(w, dict)]

    @property
    def status(self):
        return self.get("status")

    @property
    def is_draft(self):
        return self.get("status") == "draft"


class SumuClient:
    def __init__(self, api_key, base_url=None, environment="test", timeout=DEFAULT_TIMEOUT, session=None):
        if not api_key:
            raise ValueError("SUMU API key is required")
        self.api_key = api_key
        self.environment = environment
        if base_url:
            self.base_url = base_url.rstrip("/")
        else:
            self.base_url = LIVE_BASE_URL if environment == "live" else SANDBOX_BASE_URL
        self.timeout = timeout
        self.session = session or requests.Session()

    def _headers(self, idempotency_key=None):
        headers = {"X-API-Key": self.api_key, "Content-Type": "application/json"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _request(self, method, path, json=None, params=None, idempotency_key=None, raw=False, envelope=False):
        url = f"{self.base_url}{path}"
        try:
            response = self.session.request(
                method,
                url,
                json=json,
                params=params,
                headers=self._headers(idempotency_key),
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            _logger.warning("SUMU API network error calling %s %s: %s", method, path, exc.__class__.__name__)
            raise SumuApiError(status_code=0, error_code="NETWORK_ERROR", message=str(exc)) from exc

        if response.status_code >= 400:
            raise SumuApiError.from_response(response)

        if raw:
            return response
        if response.status_code == 204 or not response.content:
            return SumuResponse({}, http_status=response.status_code) if envelope else {}
        try:
            parsed = response.json()
        except ValueError as exc:
            raise SumuApiError(
                status_code=response.status_code,
                error_code="INVALID_RESPONSE",
                message="SUMU returned a response that is not JSON",
            ) from exc
        if envelope:
            if isinstance(parsed, dict) and "data" in parsed:
                data = parsed.get("data")
                return SumuResponse(
                    data,
                    http_status=response.status_code,
                    message=parsed.get("message"),
                    warnings=(data or {}).get("warnings") if isinstance(data, dict) else None,
                    request_id=parsed.get("request_id"),
                )
            return SumuResponse(parsed if isinstance(parsed, dict) else {}, http_status=response.status_code)
        if isinstance(parsed, dict) and "data" in parsed:
            return parsed["data"]
        return parsed

    def health_check(self):
        """GET /health. Needs no key: use verify_key() to check credentials."""
        return self._request("GET", "/health")

    def verify_key(self):
        """An authenticated call. Raises SumuApiError(401) when the key is rejected."""
        return self._request("GET", "/taxpayers", params={"limit": 1})

    def create_taxpayer(self, payload):
        return self._request("POST", "/taxpayers", json=payload)

    def list_taxpayers(self, params=None):
        return self._request("GET", "/taxpayers", params=params)

    def get_taxpayer(self, taxpayer_id):
        return self._request("GET", f"/taxpayers/{taxpayer_id}")

    def register_peppol(self, taxpayer_id, capabilities):
        return self._request(
            "POST",
            f"/taxpayers/{taxpayer_id}/peppol-registration",
            json={"capabilities": capabilities},
        )

    def offboard_peppol(self, taxpayer_id):
        return self._request("DELETE", f"/taxpayers/{taxpayer_id}/peppol-participant")

    def create_invoice(self, payload, idempotency_key):
        if not idempotency_key:
            raise ValueError("idempotency_key is required when sending an invoice")
        return self._request("POST", "/invoices", json=payload, idempotency_key=idempotency_key, envelope=True)

    def issue_draft(self, transaction_id, payload, idempotency_key):
        if not idempotency_key:
            raise ValueError("idempotency_key is required when issuing a draft")
        body = dict(payload, save_as_draft=False)
        return self._request(
            "PUT", f"/invoices/{transaction_id}", json=body, idempotency_key=idempotency_key, envelope=True
        )

    def delete_draft(self, transaction_id):
        return self._request("DELETE", f"/invoices/{transaction_id}")

    def dry_run(self, payload):
        """POST /invoices/validate. Answers 200 with ``valid`` and ``issues[]``; nothing is issued."""
        return self._request("POST", "/invoices/validate", json=payload)

    def resubmit_tax_report(self, transaction_id, taxpayer_id=None):
        params = {"taxpayer_id": taxpayer_id} if taxpayer_id else None
        return self._request("POST", f"/transactions/{transaction_id}/tax-report/resubmit", params=params)

    def get_transaction(self, transaction_id, taxpayer_id=None):
        params = {"taxpayer_id": taxpayer_id} if taxpayer_id else None
        return self._request("GET", f"/transactions/{transaction_id}", params=params)

    def list_transactions(self, params=None):
        return self._request("GET", "/transactions", params=params)

    def list_changes(self, updated_since, taxpayer_id=None, direction=None, limit=100, offset=0):
        params = {"updated_since": updated_since, "order": "asc", "limit": limit, "offset": offset}
        if taxpayer_id:
            params["taxpayer_id"] = taxpayer_id
        if direction:
            params["direction"] = direction
        return self.list_transactions(params=params)

    def download_document(self, transaction_id, kind="invoice.xml", taxpayer_id=None):
        params = {"taxpayer_id": taxpayer_id} if taxpayer_id else None
        return self._request("GET", f"/transactions/{transaction_id}/{kind}", params=params, raw=True)

    def lookup_participant(self, participant_id):
        return self._request("GET", "/participants/lookup", params={"participant_id": participant_id})

    def list_codes(self, list_code, search=None, limit=200, offset=0):
        params = {"list_code": list_code, "limit": limit, "offset": offset}
        if search:
            params["search"] = search
        return self._request("GET", "/codelist/codes", params=params)

    def remove_peppol_capability(self, taxpayer_id, capabilities):
        return self._request(
            "DELETE",
            f"/taxpayers/{taxpayer_id}/peppol-registration",
            json={"capabilities": capabilities},
        )

    def validate_ubl(self, ubl_xml):
        return self._request("POST", "/documents/validate", json={"document": ubl_xml})

    def register_webhook(self, url, events, secret, taxpayer_id=None, active=True):
        payload = {"url": url, "events": events, "secret": secret, "active": active}
        if taxpayer_id:
            payload["taxpayer_id"] = taxpayer_id
        return self._request("POST", "/webhooks", json=payload)

    def list_webhooks(self):
        return self._request("GET", "/webhooks")

    def update_webhook(self, webhook_id, **fields):
        return self._request("PATCH", f"/webhooks/{webhook_id}", json=fields)

    def delete_webhook(self, webhook_id):
        return self._request("DELETE", f"/webhooks/{webhook_id}")