"""Read-only metadata from documented CDISC Library endpoints."""
from datetime import date, datetime, timezone
import hashlib
import json
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
import httpx

CDISC_API = 'https://library.cdisc.org/api'
METADATA_LIMIT = 4 * 1024 * 1024
STANDARD_VERSION = r'^\d{1,2}[.-]\d{1,2}(?:[.-]\d{1,2})?$'
DATASET_CODE = r'^[A-Za-z][A-Za-z0-9]{1,7}$'


def retrieve_metadata(path: str, key: str) -> dict:
    if not key.strip():
        raise HTTPException(503, 'Set CDISC_API_KEY in the server configuration to access CDISC Library.')
    source = f'{CDISC_API}{path}'
    headers = {'Accept': 'application/json', 'api-key': key.strip()}
    payload = bytearray()
    try:
        with httpx.stream('GET', source, headers=headers, timeout=15, follow_redirects=False) as upstream:
            if upstream.status_code in (401, 403):
                raise HTTPException(503, 'CDISC Library rejected the configured key or its entitlement.')
            if upstream.status_code == 404:
                raise HTTPException(404, 'The requested standard, version or domain is unavailable in CDISC Library.')
            if upstream.status_code == 429 or upstream.status_code >= 500:
                raise HTTPException(503, 'CDISC Library is temporarily unavailable. Retry later.')
            if upstream.status_code != 200 or 'json' not in upstream.headers.get('content-type', '').lower():
                raise HTTPException(502, 'CDISC Library did not return metadata JSON.')
            for chunk in upstream.iter_bytes():
                if len(payload) + len(chunk) > METADATA_LIMIT:
                    raise HTTPException(502, 'CDISC metadata exceeds the workbench response limit.')
                payload.extend(chunk)
    except httpx.HTTPError:
        raise HTTPException(502, 'The server could not reach CDISC Library.') from None
    try:
        metadata = json.loads(payload)
    except (ValueError, UnicodeError):
        raise HTTPException(502, 'CDISC Library returned invalid metadata JSON.') from None
    if not isinstance(metadata, dict):
        raise HTTPException(502, 'CDISC Library returned an unexpected metadata structure.')
    return {
        'source': source, 'retrieved_at': datetime.now(timezone.utc).isoformat(),
        'source_sha256': hashlib.sha256(payload).hexdigest(), 'metadata': metadata,
    }


def attach_cdisc_library(app: FastAPI) -> None:
    def authorized_metadata(request: Request, path: str) -> dict:
        app.state.require_project(request, roles={'owner'})
        return retrieve_metadata(path, app.state.settings.cdisc_api_key)

    @app.get('/api/v5/standards/catalog')
    def catalog(request: Request):
        return authorized_metadata(request, '/mdr/products')

    @app.get('/api/v5/standards/sdtm-domain')
    def domain(request: Request,
               version: str = Query(pattern=STANDARD_VERSION), domain: str = Query(pattern=DATASET_CODE)):
        return authorized_metadata(request, f"/mdr/sdtmig/{version.replace('.', '-')}/datasets/{domain.upper()}")

    @app.get('/api/v5/standards/cdash-domain')
    def cdash(request: Request,
              version: str = Query(pattern=STANDARD_VERSION), domain: str = Query(pattern=DATASET_CODE)):
        return authorized_metadata(request, f"/mdr/cdashig/{version.replace('.', '-')}/domains/{domain.upper()}")

    @app.get('/api/v5/standards/adam-structure')
    def adam(request: Request,
             version: str = Query(pattern=STANDARD_VERSION), structure: str = Query(pattern=DATASET_CODE)):
        return authorized_metadata(request, f"/mdr/adam/adamig-{version.replace('.', '-')}/datastructures/{structure.upper()}")

    @app.get('/api/v5/standards/terminology-codelist')
    def codelist(request: Request, standard: Literal['sdtm', 'adam', 'cdash'], release: date,
                 code: str = Query(pattern=r'^[Cc]\d{3,12}$')):
        return authorized_metadata(request, f'/mdr/ct/packages/{standard}ct-{release.isoformat()}/codelists/{code.upper()}')
