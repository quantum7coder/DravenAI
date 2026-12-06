from typing import Any, Dict, List


def calculate_field_accuracy(predicted_fields: Dict[str, Any], ground_truth_fields: Dict[str, Any]) -> float:
    """
    Computes exact field accuracy between predicted fields and ground truth.
    Target: >= 90%
    """
    if not ground_truth_fields:
        return 1.0

    matches = 0
    total = len(ground_truth_fields)

    for field, expected_val in ground_truth_fields.items():
        actual_obj = predicted_fields.get(field)
        actual_val = str(actual_obj.value) if actual_obj and actual_obj.value is not None else None
        expected_str = str(expected_val) if expected_val is not None else None

        if actual_val == expected_str:
            matches += 1

    return round(matches / total, 4)


def calculate_retrieval_recall_at_k(
    retrieved_doc_ids: List[str],
    ground_truth_doc_ids: List[str],
    k: int = 5,
) -> float:
    """
    Computes Recall@k for retrieved document evidence against ground truth relevant documents.
    Target: >= 85%
    """
    if not ground_truth_doc_ids:
        return 1.0

    top_k_retrieved = set(retrieved_doc_ids[:k])
    relevant_retrieved = sum(1 for gt in ground_truth_doc_ids if gt in top_k_retrieved)
    return round(relevant_retrieved / len(ground_truth_doc_ids), 4)
