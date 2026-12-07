"""嵌入工具 —— 文本相似度计算"""

import math
import pickle
from pathlib import Path
from typing import List

from services.llm import get_embeddings

# 缓存 OPC 画像的嵌入向量，避免重复调用 API
#
# ⚠️ 2026-10-30：**必须落盘**。1551 条记录每次重算要 30~40 秒，
#    服务一重启缓存就没了 —— 用户看到的就是"点一下卡死一分钟"。
CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "embedding_cache.pkl"


def _load_cache() -> dict:
    try:
        with open(CACHE_FILE, "rb") as f:
            data = pickle.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(cache: dict) -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            pickle.dump(cache, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(CACHE_FILE)
    except Exception:
        pass  # 写不进去也不影响本次结果


_embedding_cache: dict = _load_cache()


def cosine_similarity(a: List[float], b: List[float]) -> float:
    """计算两个向量的余弦相似度 [0, 1]"""
    dot = sum(ai * bi for ai, bi in zip(a, b))
    na = math.sqrt(sum(ai ** 2 for ai in a))
    nb = math.sqrt(sum(bi ** 2 for bi in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def embed_texts(texts: List[str]) -> List[List[float]]:
    """获取文本嵌入向量（自动缓存）。空字符串返回零向量。"""
    uncached = []
    uncached_indices = []
    results = [None] * len(texts)

    for i, t in enumerate(texts):
        if not t or not t.strip():
            # 空字符串不调用 API，直接返回零向量（SiliconFlow 不接受空输入）
            results[i] = [0.0] * 1024
        elif t in _embedding_cache:
            results[i] = _embedding_cache[t]
        else:
            uncached.append(t)
            uncached_indices.append(i)

    if uncached:
        embeddings = get_embeddings(uncached)
        for idx, emb in zip(uncached_indices, embeddings):
            _embedding_cache[texts[idx]] = emb
            results[idx] = emb
        _save_cache(_embedding_cache)

    return results


def clear_cache():
    """清空嵌入缓存（内存 + 磁盘）"""
    _embedding_cache.clear()
    try:
        CACHE_FILE.unlink(missing_ok=True)
    except Exception:
        pass
