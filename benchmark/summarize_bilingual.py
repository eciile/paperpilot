"""Combine EN/FR evaluation reports, including manually scored generation answers.

Set answer_correct_manual and answer_language_correct_manual to true/false for
all answerable questions before running this summary to report those metrics.
"""
import argparse
import json
from pathlib import Path
from evaluation_metrics import language_summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('reports', nargs='+', type=Path)
    p.add_argument('--output', type=Path, default=Path('bilingual-summary-results.json'))
    args = p.parse_args()
    groups = {}; ocr = {}
    for path in args.reports:
        report = json.loads(path.read_text(encoding='utf-8'))
        if not report.get('answers'):
            raise SystemExit(f'{path}: use a report generated with --answers.')
        questions = [dict(id=r['id'], evidence=r['expected_evidence'],
                          document_language=r.get('document_language'), question_language=r.get('question_language')) for r in report['answers']]
        summary = language_summary(questions, report['retrieval'], report['answers'])
        if not summary or groups.keys() & summary.keys():
            raise SystemExit(f'{path}: language groups missing or duplicated.')
        groups.update(summary)
        if 'ocr_summary' in report:
            ocr[str(path)] = report['ocr_summary']
    result = dict(language_pairs=groups, ocr=ocr)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print('Saved', args.output)


if __name__ == '__main__':
    main()
