"""Bounded read-only public evidence adapters; callers never choose an upstream URL."""
from __future__ import annotations

import html
import json
import re
import time
from typing import Literal
from urllib.parse import quote

import httpx

from .services.data_service import now

Source = Literal['clinicaltrials', 'pubmed', 'europepmc', 'openfda']
MAX_RESPONSE_BYTES = 2_000_000
SOURCES = {'clinicaltrials':'ClinicalTrials.gov', 'pubmed':'PubMed', 'europepmc':'Europe PMC', 'openfda':'openFDA drug labels'}
PAGED_SOURCES = {'clinicaltrials', 'europepmc'}
CURSOR = re.compile(r'[!-~]{1,2048}')
EUROPE_ID = r'[A-Z][A-Z0-9]{1,9}:[A-Za-z0-9][A-Za-z0-9._-]{0,87}'


class SourceUnavailable(Exception):
    """Safe upstream failure that contains neither raw provider bodies nor URLs."""


def clean_text(value, limit=4000):
    if not isinstance(value, str):
        return ''
    value = html.unescape(value[:limit * 4])
    value = re.sub(r'<[^>]*>', ' ', value)
    value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', value)
    return re.sub(r'\s+', ' ', value).strip()[:limit]


def citation_url(source, identifier):
    patterns = {'clinicaltrials':r'NCT\d{8}', 'pubmed':r'\d{1,12}', 'europepmc':EUROPE_ID,
                'openfda':r'[a-zA-Z0-9_-]{1,100}'}
    if source not in patterns or not re.fullmatch(patterns[source], identifier):
        raise ValueError('Invalid evidence identifier.')
    if source == 'clinicaltrials':
        return 'https://clinicaltrials.gov/study/' + identifier
    if source == 'pubmed':
        return 'https://pubmed.ncbi.nlm.nih.gov/' + identifier + '/'
    if source == 'europepmc':
        provider, identifier = identifier.split(':', 1)
        return f'https://europepmc.org/article/{provider}/{identifier}'
    return 'https://api.fda.gov/drug/label.json?search=id:' + quote('"' + identifier + '"', safe='')


def _get(client, url, params, *, empty_404=False, time_limit=12):
    for attempt in range(2):
        try:
            return _get_once(client, url, params, empty_404=empty_404, time_limit=time_limit)
        except httpx.HTTPStatusError as exc:
            if attempt or exc.response.status_code not in (502, 503, 504):
                raise
        except (httpx.TimeoutException, httpx.NetworkError):
            if attempt:
                raise
        time.sleep(0.3)


def _get_once(client, url, params, *, empty_404, time_limit):
    started = time.monotonic()
    with client.stream('GET', url, params=params, follow_redirects=False) as response:
        no_matches = empty_404 and response.status_code == 404
        if not no_matches:
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError('Unexpected upstream status.')
        raw = bytearray()
        for chunk in response.iter_bytes(chunk_size=65536):
            raw.extend(chunk)
            if len(raw) > MAX_RESPONSE_BYTES or time.monotonic() - started > time_limit:
                raise ValueError('Upstream response limit reached.')
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError('Expected upstream object.')
        if no_matches:
            # Distinguish the documented openFDA empty search from routing/errors.
            error = result.get('error', {})
            if not isinstance(error,dict) or error.get('code') != 'NOT_FOUND' or error.get('message') != 'No matches found!':
                raise ValueError('Unexpected upstream 404.')
            return {'results':[], 'meta':{'results':{'total':0}}}
        return result


def _total(value):
    try:
        number = int(value)
        return number if number >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _item(source, identifier, title, summary, published, stamp):
    return {'source':source, 'id':identifier, 'title':clean_text(title, 500) or identifier,
            'summary':clean_text(summary), 'url':citation_url(source, identifier),
            'citation':SOURCES[source] + ' · ' + identifier,
            'published_at':clean_text(published, 80) or None, 'retrieved_at':stamp}


def trial_details(protocol, record):
    design = protocol.get('designModule') or {}
    status = protocol.get('statusModule') or {}
    sponsors = protocol.get('sponsorCollaboratorsModule') or {}
    interventions = protocol.get('armsInterventionsModule') or {}
    outcomes = protocol.get('outcomesModule') or {}
    locations = (protocol.get('contactsLocationsModule') or {}).get('locations') or []
    documents = (record.get('documentSection') or {}).get('largeDocumentModule') or {}

    def names(values):
        return [label for value in (values or [])[:20] if (label := clean_text(value, 160))]

    enrollment = (design.get('enrollmentInfo') or {}).get('count')
    availability = record.get('hasResults')
    details = {
        'phases': names(design.get('phases')),
        'status': clean_text(status.get('overallStatus'), 80) or None,
        'enrollment': enrollment if type(enrollment) is int and enrollment >= 0 else None,
        'enrollment_type': clean_text((design.get('enrollmentInfo') or {}).get('type'), 30) or None,
        'sponsor': clean_text((sponsors.get('leadSponsor') or {}).get('name'), 300) or None,
        'conditions': names((protocol.get('conditionsModule') or {}).get('conditions')),
        'interventions': names([item.get('name') for item in (interventions.get('interventions') or [])[:20]]),
        'has_results': availability if type(availability) is bool else None,
        'documents_reported': len(documents['largeDocs']) if isinstance(documents.get('largeDocs'), list) else None,
    }
    for field, key in (('study_start','startDateStruct'), ('primary_completion','primaryCompletionDateStruct'),
                       ('study_completion','completionDateStruct')):
        reported = clean_text((status.get(key) or {}).get('date'), 20)
        if reported:
            details[field] = reported
    eligibility = clean_text((protocol.get('eligibilityModule') or {}).get('eligibilityCriteria'))
    if eligibility:
        details['eligibility_excerpt'] = eligibility
    for field, key in (('primary_outcomes', 'primaryOutcomes'), ('secondary_outcomes', 'secondaryOutcomes')):
        measures = names([row.get('measure') for row in (outcomes.get(key) or [])[:10]])
        if measures:
            details[field] = measures
    countries = list(dict.fromkeys(clean_text(row.get('country'), 100) for row in locations))
    if locations:
        details['locations_reported'] = len(locations)
        details['countries'] = [country for country in countries if country][:20]
    return details


def search(source: Source, query: str, limit: int = 10, *, cursor: str | None = None, client=None):
    if source not in SOURCES or not 1 <= limit <= 20 or not query.strip() or len(query) > 300:
        raise ValueError('Invalid source, query or limit.')
    if cursor is not None and (source not in PAGED_SOURCES or not CURSOR.fullmatch(cursor)):
        raise ValueError('Invalid paging cursor.')
    if client is None:
        with httpx.Client(timeout=httpx.Timeout(18 if source == 'europepmc' else 10, connect=8), follow_redirects=False,
                          headers={'Accept':'application/json','User-Agent':'CTI-Research-Workbench'}) as upstream:
            return search(source, query, limit, cursor=cursor, client=upstream)
    stamp = now()
    next_cursor = None
    try:
        if source == 'clinicaltrials':
            identifier_search = re.fullmatch(r'NCT\d{8}', query.strip().upper())
            expression = f'AREA[NCTId]{identifier_search[0]}' if identifier_search else query
            params = {'query.term':expression,'pageSize':limit,'countTotal':'true','format':'json'}
            if cursor is not None:
                params['pageToken'] = cursor
            data = _get(client, 'https://clinicaltrials.gov/api/v2/studies', params)
            records = data['studies']
            if not isinstance(records, list):
                raise ValueError('Invalid studies.')
            items = []
            for record in records[:limit]:
                protocol = record['protocolSection']
                identification = protocol['identificationModule']
                identifier = identification['nctId']
                published = protocol.get('statusModule', {}).get('lastUpdatePostDateStruct', {}).get('date')
                item = _item(source, identifier, identification.get('briefTitle'),
                    protocol.get('descriptionModule', {}).get('briefSummary'), published, stamp)
                item['trial'] = trial_details(protocol, record)
                items.append(item)
            total = _total(data.get('totalCount'))
            next_cursor = data.get('nextPageToken')
        elif source == 'pubmed':
            found = _get(client, 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi',
                {'db':'pubmed','term':query,'retmode':'json','retmax':limit,'sort':'relevance'})['esearchresult']
            ids = found['idlist']
            if not isinstance(ids, list) or any(not isinstance(i,str) or not re.fullmatch(r'\d{1,12}', i) for i in ids[:limit]):
                raise ValueError('Invalid PubMed identifiers.')
            ids = ids[:limit]
            items = []
            if ids:
                summaries = _get(client, 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi',
                    {'db':'pubmed','id':','.join(ids),'retmode':'json'})['result']
                for identifier in ids:
                    record = summaries[identifier]
                    # ESummary supplies bibliographic metadata, not an article abstract.
                    authors = ', '.join(clean_text(a.get('name'),100) for a in record.get('authors', [])[:6])
                    summary = ' · '.join(filter(None,[clean_text(record.get('fulljournalname'),300),authors]))
                    items.append(_item(source, identifier, record.get('title'),summary,record.get('pubdate'),stamp))
            total = _total(found.get('count'))
        elif source == 'europepmc':
            params = {'query':query, 'pageSize':limit, 'format':'json', 'resultType':'lite'}
            if cursor is not None:
                params['cursorMark'] = cursor
            data = _get(client, 'https://www.ebi.ac.uk/europepmc/webservices/rest/search', params, time_limit=20)
            records = data['resultList']['result']
            if not isinstance(records, list):
                raise ValueError('Invalid publications.')
            items = []
            for record in records[:limit]:
                identifier = f"{record.get('source')}:{record.get('id')}"
                if not record.get('id') or not re.fullmatch(EUROPE_ID, identifier):
                    continue
                summary = ' · '.join(filter(None, [clean_text(record.get('journalTitle'),300),
                                                  clean_text(record.get('authorString'),600)]))
                items.append(_item(source, identifier, record.get('title'), summary,
                                   record.get('firstPublicationDate') or record.get('pubYear'), stamp))
            total = _total(data.get('hitCount'))
            next_cursor = data.get('nextCursorMark') if records and (cursor is not None or total is None or total > len(records)) else None
        else:
            # Quote user text as a literal phrase; never accept an openFDA query expression.
            phrase = query.replace('\\','\\\\').replace('"','\\"')
            data = _get(client, 'https://api.fda.gov/drug/label.json',
                {'search':'(openfda.brand_name:"'+phrase+'" OR indications_and_usage:"'+phrase+'")','limit':limit}, empty_404=True)
            records = data['results']
            if not isinstance(records, list):
                raise ValueError('Invalid drug labels.')
            items = []
            for record in records[:limit]:
                brands = record.get('openfda',{}).get('brand_name',[])
                indications = record.get('indications_and_usage',[])
                if not isinstance(brands,list) or not isinstance(indications,list):
                    raise ValueError('Invalid label content.')
                items.append(_item(source,record['id'],', '.join(clean_text(b,100) for b in brands[:5]),
                    ' '.join(clean_text(v,2000) for v in indications[:2]),record.get('effective_time'),stamp))
            total = _total(data.get('meta',{}).get('results',{}).get('total'))
        result = {'source':source,'query':query,'items':items,'total':total,'retrieved_at':stamp,'limit':limit}
        if source in PAGED_SOURCES:
            result['next_cursor'] = next_cursor if isinstance(next_cursor, str) and next_cursor not in (cursor, '*') and CURSOR.fullmatch(next_cursor) else None
        return result
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise SourceUnavailable(SOURCES[source] + ' is unavailable or returned an invalid response. Retry later.') from None
