import {downloadText} from '../api';
import evidence from './protocolReviewEvidence.json';
import screening from './riskReviewEvidence.json';
import {ExpandedResearchEvidence} from './ExpandedResearchEvidence';

const columns = [
  'nct_id', 'study', 'protocol_version', 'protocol_version_scope', 'protocol_date',
  'protocol_version_match_status', 'protocol_sha256', 'candidate_source_url',
  'fixed_reference_pci', 'training_relative_pci', 'pci_component_coverage', 'missing_components',
] as const;

function exportProfiles() {
  const toCell = (value: unknown) => '"' + String(value ?? '').replaceAll('"', '""') + '"';
  const lines = evidence.protocols.map(row => columns.map(key => toCell(row[key])).join(','));
  downloadText([columns.join(','), ...lines].join('\r\n') + '\r\n', 'cti-protocol-review-evidence.csv', 'text/csv');
}

export function ProtocolReviewEvidence() {
  return (
    <section className="panel" aria-labelledby="protocol-review-heading">
      <header className="panel-heading">
        <h2 id="protocol-review-heading">Reviewer protocol evidence</h2>
        <button type="button" className="btn secondary" onClick={exportProfiles}>Export evidence CSV</button>
      </header>
      <div className="panel-padding">
        <p>{evidence.sourceDocuments} supplied PDFs cover {evidence.uniqueProtocols} of {evidence.ratedStudies} rated studies. {evidence.completeInputs} have six verified PCI inputs. Exact rated-revision matches: {evidence.verifiedExactMatches}.</p>
        <p className="small muted">This separate research sample uses dated protocol documents. Its trial-level rating links leave the rated revisions unverified.</p>
        <details>
          <summary>Show versions and PCI completeness</summary>
          <div className="table-wrap">
            <table>
              <thead><tr>
                <th scope="col">Study</th><th scope="col">Protocol revision</th><th scope="col">Inputs</th>
                <th scope="col">Fixed PCI</th><th scope="col">Training-relative PCI</th><th scope="col">Rating linkage</th>
              </tr></thead>
              <tbody>{evidence.protocols.map(row => (
                <tr key={row.protocol_sha256}>
                  <th scope="row">{row.study}<small className="block muted">{row.nct_id}</small></th>
                  <td>{row.protocol_version} · {row.protocol_date}<small className="block muted">{row.protocol_version_scope}</small></td>
                  <td>{row.pci_component_coverage}{row.missing_components && (
                    <small className="block muted">Missing {row.missing_components.replaceAll('|', ', ').replaceAll('_', ' ')}</small>
                  )}</td>
                  <td>{row.fixed_reference_pci?.toFixed(2) ?? 'Incomplete'}</td>
                  <td>{row.training_relative_pci?.toFixed(2) ?? 'Unavailable'}</td>
                  <td>{row.protocol_version_match_status === 'study_level_only' ? 'Study-level only' : row.protocol_version_match_status}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </details>
        <details>
          <summary>Independent cohort risk screening</summary>
          <p className="small muted">Fixed research cutoffs were selected on development data. Sensitivity and precision use resolved labels. The false-alert bounds include unresolved outcomes.</p>
          <div className="table-wrap">
            <table>
              <thead><tr>
                <th scope="col">Cohort</th><th scope="col">Cutoff</th><th scope="col">Sensitivity</th>
                <th scope="col">Precision</th><th scope="col">False alerts per 100</th>
              </tr></thead>
              <tbody>{screening.cutoffs.map(row => (
                <tr key={`${row.cohort}-${row.cutoff}`}>
                  <th scope="row">{row.cohort}</th><td>{row.cutoff.toFixed(2)}</td>
                  <td>{(100 * row.sensitivity).toFixed(1)}%</td>
                  <td>{(100 * row.precision).toFixed(1)}%</td>
                  <td>{row.falseAlerts.map(bound => bound.toFixed(2)).join('–')}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <p className="small muted">At two modeled weekly slots, two-stage screening found {screening.twoStage.map(row => `${row.detected} known prolonged trials in ${row.cohort}`).join(' and ')}. Measured capacity and clinical benefit remain unverified.</p>
        </details>
        <ExpandedResearchEvidence/>
      </div>
    </section>
  );
}
