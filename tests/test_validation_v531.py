"""Software tests for the reviewer validation workflow. These trials are fixtures."""

import csv
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import validation_v531 as validation
from reviewer_evidence import expert, fingerprint
from types import SimpleNamespace


def date_value(value):
    return date.fromisoformat(value)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)

    def csv(self,name,rows):
        path=self.root/name
        with path.open('w',encoding='utf-8',newline='') as file:
            writer=csv.DictWriter(file,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return path

    def baseline(self,name,rows,extra=()):
        index=self.csv(name+'-index.csv',[{'nct_id':key,'prediction_date':start} for key,start,_,_ in rows])
        archive=self.root/(name+'-snapshots.jsonl')
        records=[self.snapshot(key,str(date_value(start)-timedelta(days=1)),enrollment) for key,start,_,enrollment in rows]
        archive.write_text('\n'.join(json.dumps(row) for row in records+list(extra)),encoding='utf-8')
        result=validation.reconstruct(index,archive)
        output=self.root/(name+'.json')
        validation.write_new(output,result)
        return output,result

    def snapshot(self,key,posted,enrollment):
        return {'nct_id':key,'source_version':'fixture-'+posted,'source_url':'https://clinicaltrials.gov/study/'+key,
                'public_posted_date':posted,'predictors':{'planned_enrollment':enrollment,'phase':'PHASE2'}}

    def outcomes(self,name,rows,cohorts=False):
        result=[]
        for i,(key,start,duration,_) in enumerate(rows):
            last=date_value(start)+timedelta(days=duration)
            result.append({'nct_id':key,'last_observed_date':str(last),'outcome_available_date':str(last+timedelta(days=1)),
                           'event_observed':'1',**({'cohort':'B' if i%2 else 'A'} if cohorts else {})})
        return self.csv(name,result)

    def test_reconstruction_uses_latest_whole_snapshot_before_start(self):
        key='NCT99999991'
        late=self.snapshot(key,'2010-03-01',999)
        same_day=self.snapshot(key,'2010-02-01',888)
        older=self.snapshot(key,'2010-01-01',777)
        path,report=self.baseline('dates',[(key,'2010-02-01',15,None)],[late,same_day,older])
        self.assertEqual(report['excluded_versions'],{'same_or_later_public_posting':2})
        self.assertIsNone(validation.load_baseline(path)[key]['predictors']['planned_enrollment'])

    def test_fit_and_evaluate_separate_roles_preserve_locked_cutoff(self):
        development=[(f'NCT990000{i:02}',f'{2010+i//4}-01-15',20 if i%2==0 else 70,20 if i%2==0 else 250) for i in range(12)]
        baseline,_=self.baseline('development',development)
        manifest=validation.fit(baseline,self.outcomes('development-outcomes.csv',development),
                                date_value('2011-01-01'),date_value('2012-01-01'),date_value('2013-01-01'),
                                50,'Software test budget only',horizon=30)
        self.assertEqual((manifest['train_trials'],manifest['calibration_trials'],manifest['cutoff_selection_trials']),(4,4,4))
        locked=self.root/'locked.json'
        validation.write_new(locked,manifest)
        external=[(f'NCT991000{i:02}','2013-03-01',20 if i<2 else 70,20 if i<2 else 250) for i in range(4)]
        external.append(development[0])
        baseline,_=self.baseline('external',external)
        outcomes=self.outcomes('external-outcomes.csv',external,cohorts=True)
        history=self.csv('history.csv',[{'nct_id':'NCT99888888'}])
        with patch.object(validation,'packaged_exposure',return_value=set()):
            report=validation.evaluate(locked,fingerprint(locked),baseline,outcomes,history)
            with self.assertRaisesRegex(ValueError,'checksum'):
                validation.evaluate(locked,'0'*64,baseline,outcomes,history)
        self.assertEqual(report['excluded_trials'],{'previously_exposed':1})
        for cohort in report['cohorts'].values():
            self.assertEqual(cohort['duration_n'],2)
            self.assertEqual(cohort['risk_operating_point']['cutoff'],manifest['selected_operating_point']['cutoff'])

    def test_expert_agreement_known_offset(self):
        source=self.csv('ratings.csv',[{'nct_id':f'NCT9920000{i}','expert_a':i*20,'expert_b':i*20,
                                      'fixed_reference_pci':i*20+4,'training_relative_pci':i*20+5,'coverage':100} for i in range(3)])
        report=expert(SimpleNamespace(input=source))
        self.assertEqual(report['expert_pair_icc_absolute_agreement_single_measure'],1)
        self.assertEqual(report['fixed_reference_agreement']['mae_bootstrap_95_percent'],[4,4])


if __name__=='__main__':
    unittest.main()
