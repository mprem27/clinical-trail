"""Find reviewable protocol sections and visit references in extracted page text."""
import re


HEADINGS = {
    'design': ('Study design', ('study design', 'overall design', 'overall study design', 'trial design')),
    'inclusion': ('Inclusion criteria', ('inclusion criteria', 'subject inclusion criteria', 'participant inclusion criteria')),
    'exclusion': ('Exclusion criteria', ('exclusion criteria', 'subject exclusion criteria', 'participant exclusion criteria')),
    'endpoints': ('Objectives and endpoints', ('objectives and endpoints', 'study objectives and endpoints', 'endpoints', 'outcome measures')),
    'primary_endpoints': ('Primary endpoints', ('primary endpoint', 'primary endpoints', 'primary outcome measures')),
    'secondary_endpoints': ('Secondary endpoints', ('secondary endpoint', 'secondary endpoints', 'secondary outcome measures')),
    'interventions': ('Study interventions', ('study intervention', 'study interventions', 'treatments administered',
                                             'study intervention administered', 'study interventions administered')),
    'schedule': ('Schedule of activities', ('schedule of activities', 'schedule of assessments', 'schedule of events',
                                           'visit schedule', 'schedule of visits', 'study visits')),
}


def _key(text: str) -> str:
    return re.sub(r'[^a-z]', '', text.lower())


HEADING_KEYS = {
    _key(alias): category for category, (_, aliases) in HEADINGS.items() for alias in aliases
}
HEADING_PREFIX = re.compile(r'^\s*(?:#+\s*)?(?:(\d+(?:\.\d+)*)(?:[.)])?\s+)?')
VISIT_REFERENCE = re.compile(
    r'\b(v\s*i\s*s\s*i\s*t|d\s*a\s*y|w\s*e\s*e\s*k|m\s*o\s*n\s*t\s*h)\s*'
    r'([+-]?\d{1,4})\b(?!\.\d)', re.IGNORECASE,
)


def _navigation(line: str) -> bool:
    return bool(re.search(r'\.{3,}\s*\d{1,3}\s*$', line))


def _running_header(line: str) -> bool:
    label = _key(line)
    return label.startswith(('confidentialandproprietary', 'clinicalstudyprotocol')) or bool(
        re.fullmatch(r'\s*(?:page\s+)?\d+\s+(?:of|/)\s+\d+\s*', line, re.IGNORECASE)
    )


def extract_outline(pages: list[dict]) -> dict:
    sections = []
    visits = []
    section_keys = set()
    visit_keys = set()
    active = None
    for page in pages:
        lines = page['text'].splitlines()
        contents = any(_key(line) in {'tableofcontents', 'contents'} for line in lines[:14])
        contents = contents or sum(_navigation(line) for line in lines) >= 3
        if contents:
            active = None
            continue
        for number, raw in enumerate(lines, 1):
            quote = raw.strip()
            if not quote or _navigation(quote) or _running_header(quote):
                continue
            prefix = HEADING_PREFIX.match(quote)
            heading, separator, tail = quote[prefix.end():].partition(':')
            category = HEADING_KEYS.get(_key(heading)) if len(heading) <= 100 else None
            if category:
                label = HEADINGS[category][0]
                key = (category, page['page'])
                if key in section_keys or len(sections) >= 64:
                    active = None
                    continue
                section_keys.add(key)
                active = {'kind': category, 'label': label, 'page': page['page'], 'line': number,
                          'quote': quote[:800], 'excerpts': []}
                sections.append(active)
                if not separator or not tail.strip():
                    continue
            else:
                numbering = prefix.group(1) or ''
                is_heading = bool(re.fullmatch(r'[A-Z][A-Z /&()–-]{4,70}', heading.strip())) and not separator
                if ('.' in numbering and len(quote) < 100) or is_heading:
                    active = None
            if active is None:
                continue

            # A bounded preview preserves the exact context and physical page.
            if page['page'] <= active['page'] + 1 and len(active['excerpts']) < 12:
                active['excerpts'].append({'page': page['page'], 'line': number, 'quote': quote[:800]})
            if active['kind'] != 'schedule' or page['page'] > active['page'] + 12 or len(visits) >= 100:
                continue
            for match in VISIT_REFERENCE.finditer(quote):
                term = _key(match.group(1))
                index = int(match.group(2))
                key = (term, index, page['page'])
                if key not in visit_keys:
                    visit_keys.add(key)
                    visits.append({'label': f'{term.title()} {index}', 'page': page['page'], 'line': number,
                                   'quote': quote[:800]})
                if len(visits) >= 100:
                    break

    kinds_found = {section['kind'] for section in sections}
    return {
        'method': 'Heading and explicit visit-marker rules',
        'review_required': True,
        'sections': sections,
        'visits': visits,
        'undetected_headings': [label for kind, (label, _) in HEADINGS.items() if kind not in kinds_found],
    }
