"""Check evaluation metrics and paired question annotations without live inference."""
import json
from pathlib import Path
from benchmark.evaluation_metrics import edit_distance, ocr_scores, language_summary

ROOT = Path(__file__).resolve().parents[1] / 'benchmark'


def test_ocr_metrics_preserve_accents_and_ignore_layout_whitespace():
    assert ocr_scores('Facture :\n1 250,50 €', 'Facture :  1 250,50\n€')['cer'] == 0
    r = ocr_scores('réception facture', 'reception facture')
    assert r['char_edits'] == 1 and r['word_edits'] == 1 and r['wer'] == .5
    assert edit_distance('abc', 'abXc') == 1
    assert ocr_scores('é', 'e\u0301')['cer'] == 0


def test_paired_questions_cover_all_four_language_combinations():
    for dataset, filename, language in [('french','questions.json','fr'),('challenge','questions_bilingual.json','en')]:
        questions = json.loads((ROOT/dataset/filename).read_text(encoding='utf-8'))
        groups = {}
        for q in questions:
            assert q['document_language'] == language
            groups.setdefault(q['pair_id'], []).append(q)
            for ev in q['evidence']:
                assert (ROOT/dataset/'documents'/ev['filename']).is_file()
        assert len(questions) == 40 and len(groups) == 20
        for pair in groups.values():
            assert {q['question_language'] for q in pair} == {'en','fr'} and len(pair) == 2
            assert pair[0]['evidence'] == pair[1]['evidence']
            assert (pair[0]['expected_answer'] is None) == (pair[1]['expected_answer'] is None)
        summary = language_summary(questions, [], [])
        assert set(summary) == {f'{language}-fr',f'{language}-en'}
        assert all(g['questions']==20 and g['answerable']==16 for g in summary.values())


def test_group_generation_does_not_invent_manual_accuracy():
    qs = [dict(id='q',document_language='fr',question_language='en',evidence=[{'filename':'x','page_number':1}]),
          dict(id='u',document_language='fr',question_language='en',evidence=[])]
    rows = [dict(id='q',mode='dense',recall=1,mrr=1,latency_ms=20)]
    answers = [dict(id='q',expected_evidence=qs[0]['evidence'],status_correct=True,citation_recall=1,citation_precision=1,latency_ms=100,answer_correct_manual=None,answer_language_correct_manual=None),
               dict(id='u',expected_evidence=[],status_correct=True,citation_recall=None,citation_precision=None,latency_ms=80)]
    result = language_summary(qs,rows,answers)['fr-en']
    assert result['retrieval']['dense']['recall'] == 1
    assert result['generation']['abstention_accuracy'] == 1
    assert result['generation']['answer_correctness'] is None
    answers[0]['answer_correct_manual'] = False
    answers[0]['answer_language_correct_manual'] = True
    result = language_summary(qs,rows,answers)['fr-en']['generation']
    assert result['answer_correctness'] == 0 and result['answer_language_accuracy'] == 1
