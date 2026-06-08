"""
Private AI Knowledge Base - 私有化知识库即服务
All data stays local. No API calls to external services.
"""

import os
import json
import hashlib
import logging
from pathlib import Path
from typing import Optional
from datetime import datetime

import httpx
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Private AI KB", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = Path("/data")
DOCS_DIR = DATA_DIR / "documents"
DB_DIR = DATA_DIR / "chroma"

DOCS_DIR.mkdir(parents=True, exist_ok=True)
DB_DIR.mkdir(parents=True, exist_ok=True)

OLLAMA_BASE = os.environ.get("OLLAMA_BASE", "http://ollama:11434")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3:latest")
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen2.5:7b")

# Global references (lazy init)
vector_store = None
embeddings = None


def get_ollama_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=OLLAMA_BASE, timeout=120.0)


async def check_ollama():
    """Check if Ollama is running"""
    async with get_ollama_client() as client:
        try:
            r = await client.get("/api/tags")
            return r.status_code == 200
        except Exception:
            return False


async def get_embedding(text: str) -> list[float]:
    """Get embedding from local Ollama"""
    async with get_ollama_client() as client:
        r = await client.post("/api/embeddings", json={
            "model": EMBED_MODEL,
            "prompt": text
        })
        r.raise_for_status()
        return r.json()["embedding"]


async def get_llm_response(system_prompt: str, user_prompt: str) -> str:
    """Get response from local LLM"""
    async with get_ollama_client() as client:
        r = await client.post("/api/chat", json={
            "model": LLM_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "stream": False,
            "options": {
                "temperature": 0.3,
                "num_predict": 2048
            }
        })
        r.raise_for_status()
        return r.json()["message"]["content"]


# ---------------------------------------------------------------------------
# Simple in-memory vector index (no external dependencies beyond Chroma)
# For MVP: use simple numpy-less cosine + JSON storage
# ---------------------------------------------------------------------------

class SimpleVectorIndex:
    """Lightweight vector store using JSON for persistence"""

    def __init__(self, db_path: Path):
        self.db_path = db_path / "index.json"
        self.chunks_file = db_path / "chunks.json"
        self.docs_file = db_path / "docs.json"
        self.chunks: list[dict] = []
        self.documents: list[dict] = []
        self._load()

    def _load(self):
        if self.chunks_file.exists():
            self.chunks = json.loads(self.chunks_file.read_text())
        if self.docs_file.exists():
            self.documents = json.loads(self.docs_file.read_text())

    def _save(self):
        self.chunks_file.write_text(json.dumps(self.chunks, ensure_ascii=False))
        self.docs_file.write_text(json.dumps(self.documents, ensure_ascii=False))

    def add_document(self, doc_id: str, filename: str):
        entry = {"id": doc_id, "filename": filename,
                 "added": datetime.now().isoformat()}
        self.documents.append(entry)
        self._save()
        return entry

    def add_chunks(self, chunks: list[dict]):
        self.chunks.extend(chunks)
        self._save()

    def list_documents(self) -> list[dict]:
        return self.documents

    def remove_document(self, doc_id: str):
        self.documents = [d for d in self.documents if d["id"] != doc_id]
        self.chunks = [c for c in self.chunks if c["doc_id"] != doc_id]
        # Also remove embedding vectors
        vec_file = self.db_path.parent / f"vecs_{doc_id}.json"
        if vec_file.exists():
            vec_file.unlink()
        self._save()

    def get_doc_chunks(self, doc_id: str):
        return [c for c in self.chunks if c["doc_id"] == doc_id]

    async def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not self.chunks:
            return []
        query_vec = await get_embedding(query)

        scored = []
        for i, chunk in enumerate(self.chunks):
            vec = chunk.get("vector")
            if not vec:
                continue
            score = self._cosine(query_vec, vec)
            scored.append((score, i, chunk))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        seen_docs = set()
        for score, _, chunk in scored[:top_k]:
            chunk_copy = {k: v for k, v in chunk.items() if k != "vector"}
            chunk_copy["score"] = round(score, 4)
            seen_docs.add(chunk_copy.get("doc_id", ""))
            results.append(chunk_copy)
        return results

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        na = sum(x * x for x in a) ** 0.5
        nb = sum(x * x for x in b) ** 0.5
        return dot / (na * nb + 1e-10)


index = SimpleVectorIndex(DB_DIR)


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------

def extract_text(filepath: Path) -> str:
    ext = filepath.suffix.lower()
    text = ""
    if ext == ".txt":
        text = filepath.read_text("utf-8", errors="replace")
    elif ext == ".md":
        text = filepath.read_text("utf-8", errors="replace")
    elif ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(filepath))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif ext == ".docx":
        from docx import Document
        doc = Document(str(filepath))
        text = "\n".join(p.text for p in doc.paragraphs)
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    return text.strip()


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    """Simple sentence-aware chunking"""
    if not text:
        return []
    sentences = text.replace("\n\n", "\n").split("\n")
    sentences = [s.strip() for s in sentences if s.strip()]

    chunks = []
    current = ""
    for sentence in sentences:
        if len(current) + len(sentence) < chunk_size:
            current += sentence + "\n"
        else:
            if current:
                chunks.append(current.strip())
            current = sentence + "\n"
    if current:
        chunks.append(current.strip())
    return chunks


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def health():
    ollama_ok = await check_ollama()
    return {"status": "ok", "ollama": ollama_ok, "docs_count": len(index.documents)}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(400, "No filename")

    ext = Path(file.filename).suffix.lower()
    if ext not in (".txt", ".md", ".pdf", ".docx"):
        raise HTTPException(400, f"Unsupported file type: {ext}")

    # Save file
    doc_id = hashlib.md5(f"{file.filename}_{datetime.now().isoformat()}".encode()).hexdigest()[:12]
    save_path = DOCS_DIR / f"{doc_id}_{file.filename}"
    content = await file.read()
    save_path.write_bytes(content)

    # Extract text
    try:
        text = extract_text(save_path)
    except Exception as e:
        save_path.unlink()
        raise HTTPException(400, f"Failed to extract text: {e}")

    if not text:
        save_path.unlink()
        raise HTTPException(400, "No text content found in file")

    # Chunk
    chunks = chunk_text(text)
    if not chunks:
        save_path.unlink()
        raise HTTPException(400, "No chunks generated from file")

    # Embed
    chunk_entries = []
    for ci, chunk_text_content in enumerate(chunks):
        try:
            vec = await get_embedding(chunk_text_content)
        except Exception as e:
            logger.warning(f"Embedding failed for chunk {ci}: {e}")
            continue
        chunk_entries.append({
            "doc_id": doc_id,
            "chunk_id": f"{doc_id}_{ci}",
            "text": chunk_text_content,
            "vector": vec
        })

    if not chunk_entries:
        save_path.unlink()
        raise HTTPException(500, "All embeddings failed")

    # Store
    index.add_document(doc_id, file.filename)
    index.add_chunks(chunk_entries)

    return {
        "doc_id": doc_id,
        "filename": file.filename,
        "chunks": len(chunk_entries),
        "total_chars": len(text)
    }


@app.get("/api/documents")
async def list_documents():
    return {"documents": index.list_documents()}


@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str):
    index.remove_document(doc_id)
    # Clean up file
    for p in DOCS_DIR.iterdir():
        if p.name.startswith(doc_id):
            p.unlink()
    return {"status": "deleted"}


@app.post("/api/query")
async def query(text: str = Query(...), top_k: int = Query(5, ge=1, le=20)):
    if not text.strip():
        raise HTTPException(400, "Query text is empty")

    results = await index.search(text, top_k)
    if not results:
        return {"answer": "知识库中暂无相关内容", "sources": []}

    # Build context
    context = "\n\n".join(
        f"[{i+1}] {r['text'][:300]}"
        for i, r in enumerate(results)
    )

    system_prompt = (
        "你是一个企业内部知识库问答助手。"
        "用给定的文档内容回答问题。"
        "如果文档内容不足以回答问题，如实说不知道。"
        "回答要简洁准确，用中文。"
    )

    user_prompt = (
        f"基于以下文档内容回答问题：\n\n"
        f"文档片段：\n{context}\n\n"
        f"问题：{text}"
    )

    try:
        answer = await get_llm_response(system_prompt, user_prompt)
    except Exception as e:
        logger.error(f"LLM query failed: {e}")
        answer = "模型响应失败，请稍后重试"

    return {
        "answer": answer,
        "sources": [
            {
                "doc_id": r["doc_id"],
                "text": r["text"][:200],
                "score": r["score"]
            }
            for r in results
        ]
    }


@app.post("/api/reindex")
async def reindex():
    """Re-index all documents"""
    index.chunks.clear()
    index.documents.clear()
    for f in DB_DIR.glob("*.json"):
        f.unlink()

    doc_count = 0
    for p in DOCS_DIR.iterdir():
        if p.is_file() and p.suffix.lower() in (".txt", ".md", ".pdf", ".docx"):
            text = extract_text(p)
            if not text:
                continue
            chunks = chunk_text(text)
            if not chunks:
                continue

            doc_id = p.stem.split("_")[0]
            chunk_entries = []
            for ci, ct in enumerate(chunks):
                try:
                    vec = await get_embedding(ct)
                except Exception:
                    continue
                chunk_entries.append({
                    "doc_id": doc_id,
                    "chunk_id": f"{doc_id}_{ci}",
                    "text": ct,
                    "vector": vec
                })
            if chunk_entries:
                index.add_document(doc_id, p.name)
                index.add_chunks(chunk_entries)
                doc_count += 1

    return {"reindexed": doc_count, "total_docs": len(index.documents)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
