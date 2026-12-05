# 精排属于后检索阶段。检索完成以后，精排模型，根据检索结果，找到语义上更相关的。
# src/agents/knowledge/reranker.py

from __future__ import annotations
from loguru import logger

from pydantic import BaseModel, Field

from core.config import get_llm
from src.core.config import get_settings

settings = get_settings()

MAX_CANDIDATES = 10
MAX_EXTRACT_CHARS = 400


class RerankOutput(BaseModel):
    """LLM 精排的结构化输出：按相关性从高到低的文档下标"""
    ranked: list[int] = Field(description="文档下标，按相关性从高到低排列")


async def rerank_docs(
        query: str,
        documents: list[dict],
        top_k: int = 3,
) -> list[dict]:
    """
    使用 DashScope Reranker 对检索结果精排。
    输入：query + 粗检索结果列表（每个元素含 "text" 字段）
    输出：按相关性重排后的 top_k 结果
    """
    if not documents:
        return []

    if len(documents) <= top_k:
        return documents

    try:
        candidates = documents[:MAX_CANDIDATES]
        excerpts = "\n".join(
            f"[{i}] {(doc.get('text') or '')[:MAX_EXTRACT_CHARS]}"
            for i, doc in enumerate(candidates)
        )
        prompt = (
            "你是医学文献相关性评估员。根据候选文档与用户问题的语义相关程度，"
            f"挑出最相关的 {top_k} 篇，输出其下标，按相关性从高到低排列。\n"
            '只返回 JSON：{"ranked": [下标列表]}\n\n'
            f"用户问题：{query}\n\n候选文档：\n{excerpts}"
        )

        llm = get_llm(temperature=0.0)
        structured = llm.with_structured_output(RerankOutput)
        result = await structured.ainvoke(prompt)

        # 校验 LLM 返回的下标：去重、范围限定、按其给的顺序取前 top_k
        seen: set[int] = set()
        picked: list[int] = []
        for idx in result.ranked:
            if isinstance(idx, int) and 0 <= idx < len(candidates) and idx not in seen:
                seen.add(idx)
                picked.append(idx)
            if len(picked) == top_k:
                break

        # LLM 漏选时按原顺序不起，保证永远返回 top_k 条
        for i in range(len(candidates)):
            if len(picked) >= top_k:
                break
            if i not in seen:
                picked.append(i)

        reranked = []
        for rank, idx in enumerate(picked):
            doc = candidates[idx].copy()
            doc["rerank_score"] = 1.0 - rank*0.1
            reranked.append(doc)
        return reranked

    except Exception as e:
        logger.warning(f"LLM 精排异常，回退到向量距离排序: {e}")
        return documents[:top_k]











