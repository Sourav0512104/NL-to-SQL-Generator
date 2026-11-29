# Evaluation Report

- **Total:** 897
- **Execution Accuracy:** 38.5%
- **Exact Match:** 4.6%
- **Valid SQL:** 100.0%
- **Hallucination Rate:** 27.7%
- **Coverage:** 93.0%
- **Abstention F1:** 31.1%

## By Noise Type

| Type | Count | EX | Halluc | Abstain |
|---|---:|---:|---:|---:|
| oracle | 39 | 41.0% | 24.3% | 5.1% |
| clean | 39 | 41.0% | 27.0% | 5.1% |
| irrelevant_injection | 117 | 41.0% | 29.3% | 0.9% |
| near_match_distractors | 117 | 23.9% | 33.3% | 5.1% |
| required_element_omission | 117 | 0.0% | 23.6% | 23.9% |
| misleading_descriptions | 117 | 41.0% | 27.0% | 5.1% |
| stale_metadata | 117 | 41.0% | 27.0% | 5.1% |
| value_distractors | 117 | 41.0% | 27.0% | 5.1% |
| duplication_ordering | 117 | 41.0% | 27.0% | 5.1% |