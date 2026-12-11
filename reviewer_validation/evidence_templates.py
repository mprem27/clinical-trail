"""Create empty intake schemas and a blinded assignment index."""

import csv
from pathlib import Path
import sys

from PCI_Expert_Validation import ABSTRACTION_FIELDS, RATING_FIELDS, manifest_rows

CAPACITY = ['site_id','week_of','incoming_trials','available_staff_hours','minutes_per_review','attendees','measurement_method']
ACTIONS = ['site_id','assignment_id','reviewer_id','reviewed_on','review_mode','total_person_minutes',
           'actionable','unnecessary_alert','findings','feedback']
EXTERNAL = ['research_source','rating_id','nct_id','rating_source_url','protocol_url','protocol_sha256',
            'rated_revision_label','protocol_revision_label','proof_location','verified_by','verified_on',
            'reported_rating','reported_scale','assessment_date','sponsor_protocol_id']


def write(path,fields,rows=()):
    with path.open('w',newline='',encoding='utf-8') as file:
        writer=csv.DictWriter(file,fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main(output):
    output.mkdir(parents=True,exist_ok=True)
    inputs={'Independent_Expert_Rating_Template.csv':RATING_FIELDS,
            'PCI_Protocol_Abstraction_Template.csv':ABSTRACTION_FIELDS,
            'Measured_Review_Capacity_Template.csv':CAPACITY,
            'Alert_Actionability_Template.csv':ACTIONS}
    inputs.update({f'{name}_Revision_Linkage_Template.csv':EXTERNAL for name in ('3CTN','Willigers','Italian_OPAL')})
    inputs['Minnesota_Review_Capacity_Template.csv']=CAPACITY
    for file,fields in inputs.items():
        write(output/file,fields)
    manifest=manifest_rows(output/'Protocol_Version_Manifest.csv')
    allowed=['assignment_id','document_sha256','registry_document_date','protocol_url','pdf_pages']
    write(output/'Blinded_Protocol_Assignments.csv',allowed,manifest[allowed].to_dict('records'))


if __name__=='__main__':
    main(Path(sys.argv[1]))
