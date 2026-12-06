from typing import Dict, List, Tuple
from uuid import UUID

from ai_engine.schemas.search import SearchResultItem


def reciprocal_rank_fusion(
    ranked_lists: List[List[SearchResultItem]],
    k: int = 60,
    top_n: int = 5,
) -> List[SearchResultItem]:
    """
    Fuses multiple ranked search result lists using Reciprocal Rank Fusion:
    RRF_score(item) = sum( 1.0 / (k + rank_i) )
    Never compares raw BM25 / lexical scores and cosine similarities directly.
    Returns fused results sorted by score descending, up to top_n items.
    """
    scores: Dict[Tuple[UUID, int], float] = {}
    item_map: Dict[Tuple[UUID, int], SearchResultItem] = {}

    for r_list in ranked_lists:
        for rank, item in enumerate(r_list, start=1):
            key = (item.document_id, item.page_start)
            if key not in scores:
                scores[key] = 0.0
                item_map[key] = item

            scores[key] += 1.0 / (k + rank)

    # Sort keys by accumulated RRF score descending
    sorted_keys = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)

    fused_results: List[SearchResultItem] = []
    for key in sorted_keys[:top_n]:
        orig = item_map[key]
        fused_item = SearchResultItem(
            chunk_id=orig.chunk_id,
            document_id=orig.document_id,
            filename=orig.filename,
            page_start=orig.page_start,
            page_end=orig.page_end,
            snippet=orig.snippet,
            score=round(scores[key], 6),
            retrieval_method="hybrid",
        )
        fused_results.append(fused_item)

    return fused_results
