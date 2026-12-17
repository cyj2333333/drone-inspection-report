"""第 2 环 · 语料入库 + 检索（RAG 骨架）。

- 01 入库：corpus/{regulations,cases} 下的 txt/md → 按段落切分 → chromadb 持久化
- 02 检索：query → top-k 片段（附来源文件名）
- Embedding：默认 chromadb 内置 all-MiniLM-L6-v2（首次运行自动下载，之后离线可用）。
  中文法规为短句条文，MiniLM 的多语言近似匹配足够演示链路；换 bge-m3 只需替换
  embedding_fn（保持接口一致即可，属 W2-W3 的正常升级项）。

用法：
  python 01_ingest_retrieve.py ingest     # 重建索引
  python 01_ingest_retrieve.py query "飞行高度限制"   # 单条检索验证
"""
from __future__ import annotations

import sys
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions

CORPUS = Path(__file__).resolve().parent.parent / "corpus"
DB_DIR = Path(__file__).resolve().parent / "out" / "chroma_db"
COLLECTION = "lowalt_corpus"

CHUNK_MAX_CHARS = 500


def read_docs() -> list[dict]:
    docs: list[dict] = []
    for sub in ("regulations", "cases"):
        for p in sorted((CORPUS / sub).glob("*")):
            if p.suffix.lower() not in {".txt", ".md"}:
                continue
            text = p.read_text(encoding="utf-8")
            docs.append({"source": p.name, "kind": sub, "text": text})
    return docs


def split_chunks(text: str) -> list[str]:
    """法规按"第X条"边界切分（每条一块），案例报告按空行分段。"""
    import re

    chunks: list[str] = []
    if "第一条" in text and "第" in text:  # 法规文本：按条文切
        # 去掉来源头两行后按条文边界切
        body_start = text.find("第一章")
        body = text[body_start:] if body_start != -1 else text
        articles = re.split(r"(?=第[一二三四五六七八九十百零]+条)", body)
        buf = ""
        for art in articles:
            art = art.strip()
            if not art:
                continue
            if len(buf) + len(art) > CHUNK_MAX_CHARS and buf:
                chunks.append(buf)
                buf = ""
            if len(art) <= CHUNK_MAX_CHARS:
                if buf:  # 短条文并入缓冲
                    buf += "\n" + art
                else:
                    buf = art
            else:
                if buf:
                    chunks.append(buf)
                    buf = ""
                chunks.append(art)  # 超长条文整块保留（不丢内容）
        if buf.strip():
            chunks.append(buf)
        return [c.strip() for c in chunks if c.strip() and len(c.strip()) > 10]

    for para in [p.strip() for p in text.split("\n\n") if p.strip() and len(p.strip()) > 10]:
        if len(para) <= CHUNK_MAX_CHARS:
            chunks.append(para)
            continue
        buf = ""
        for sent in para.replace("。", "。\n").split("\n"):
            if len(buf) + len(sent) > CHUNK_MAX_CHARS and buf:
                chunks.append(buf.strip())
                buf = ""
            buf += sent
        if buf.strip():
            chunks.append(buf.strip())
    return chunks


def get_collection(reset: bool = False):
    client = chromadb.PersistentClient(path=str(DB_DIR))
    if reset:
        try:
            client.delete_collection(COLLECTION)
        except Exception:
            pass
    ef = embedding_functions.DefaultEmbeddingFunction()
    return client.get_or_create_collection(COLLECTION, embedding_function=ef)


def ingest() -> None:
    col = get_collection(reset=True)
    total = 0
    for doc in read_docs():
        chunks = split_chunks(doc["text"])
        if not chunks:
            continue
        ids = [f"{doc['source']}::{i}" for i in range(len(chunks))]
        metas = [{"source": doc["source"], "kind": doc["kind"]}] * len(chunks)
        col.add(ids=ids, documents=chunks, metadatas=metas)
        total += len(chunks)
        print(f"[ingest] {doc['source']}: {len(chunks)} chunks")
    print(f"OK total {total} chunks -> {DB_DIR}")


def query(q: str, k: int = 4) -> list[dict]:
    col = get_collection()
    res = col.query(query_texts=[q], n_results=k)
    out = []
    for doc, meta, dist in zip(
        res["documents"][0], res["metadatas"][0], res["distances"][0]
    ):
        out.append({"text": doc, "source": meta["source"], "kind": meta["kind"],
                    "distance": round(dist, 4)})
    return out


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "ingest":
        ingest()
    elif cmd == "query":
        q = sys.argv[2] if len(sys.argv) > 2 else "无人机的飞行高度限制"
        for i, r in enumerate(query(q), 1):
            print(f"--- #{i} [{r['kind']}/{r['source']}] dist={r['distance']}")
            print(r["text"][:200])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
