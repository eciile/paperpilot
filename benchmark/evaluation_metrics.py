"""Metrics for OCR and bilingual evaluation; Python standard library only."""
from collections import defaultdict
import unicodedata


def normalized_text(text):
    # Preserve case, accents, punctuation and reading order; ignore layout whitespace.
    return ' '.join(unicodedata.normalize('NFC', text).split())


def edit_distance(reference, observed):
    """Levenshtein distance over strings or token sequences, with O(min(n,m)) memory."""
    if len(reference) < len(observed):
        reference, observed = observed, reference
    previous = list(range(len(observed) + 1))
    for i, a in enumerate(reference, 1):
        current = [i]
        for j, b in enumerate(observed, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j-1] + (a != b)))
        previous = current
    return previous[-1]


def ocr_scores(reference, observed):
    ref, got = normalized_text(reference), normalized_text(observed)
    ref_words, got_words = ref.split(), got.split()
    char_errors = edit_distance(ref, got)
    word_errors = edit_distance(ref_words, got_words)
    return dict(reference_chars=len(ref), char_edits=char_errors,
                cer=char_errors / len(ref) if ref else None,
                reference_words=len(ref_words), word_edits=word_errors,
                wer=word_errors / len(ref_words) if ref_words else None)


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def retrieval_summary(rows):
    return {mode: {key: mean([r[key] for r in rows if r['mode'] == mode])
                   for key in ('recall', 'mrr', 'latency_ms')}
            for mode in ('lexical', 'dense', 'hybrid')}


def language_summary(questions, retrieval, answers):
    groups = defaultdict(list)
    for q in questions:
        if q.get('document_language') and q.get('question_language'):
            groups[f"{q['document_language']}-{q['question_language']}"].append(q)
    summary = {}
    for key, qs in sorted(groups.items()):
        ids = {q['id'] for q in qs}
        ret = [r for r in retrieval if r['id'] in ids]
        gen = [r for r in answers if r['id'] in ids]
        answerable = [r for r in gen if r['expected_evidence']]
        unanswerable = [r for r in gen if not r['expected_evidence']]
        # Do not publish a manual accuracy estimate from a partially graded group.
        manual = [r.get('answer_correct_manual') for r in answerable]
        lang_manual = [r.get('answer_language_correct_manual') for r in answerable]
        g = None
        if gen:
            g = dict(requests=len(gen), status_accuracy=mean([r['status_correct'] for r in gen]),
                abstention_accuracy=mean([r['status_correct'] for r in unanswerable]),
                answerable_response_rate=mean([r['status_correct'] for r in answerable]),
                citation_recall=mean([r['citation_recall'] for r in answerable]),
                citation_precision=mean([r['citation_precision'] for r in gen]),
                mean_latency_ms=mean([r['latency_ms'] for r in gen]),
                manually_graded=sum(v is not None for v in manual),
                answer_correctness=mean(manual) if manual and all(v is not None for v in manual) else None,
                manually_language_graded=sum(v is not None for v in lang_manual),
                answer_language_accuracy=mean(lang_manual) if lang_manual and all(v is not None for v in lang_manual) else None)
        summary[key] = dict(questions=len(qs), answerable=sum(bool(q['evidence']) for q in qs),
                            retrieval=retrieval_summary(ret), generation=g)
    return summary
