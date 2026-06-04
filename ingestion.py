
"""ingestion.py — Multi-format document ingestion pipeline."""
import hashlib
from abc import ABC, abstractmethod
from pathlib import Path

import fitz  # PyMuPDF
from bs4 import BeautifulSoup
from langchain.text_splitter import RecursiveCharacterTextSplitter


class DocumentParser(ABC):
    @abstractmethod
    def parse(self, content: bytes, metadata: dict) -> list[dict]:
        ...


class PDFParser(DocumentParser):
    def parse(self, content: bytes, metadata: dict) -> list[dict]:
        doc = fitz.open(stream=content, filetype="pdf")
        pages = []
        for i, page in enumerate(doc):
            text = page.get_text()
            if text.strip():
                pages.append({
                    "content": text,
                    "metadata": {**metadata, "page": i + 1, "type": "pdf"},
                })
        return pages


class MarkdownParser(DocumentParser):
    def parse(self, content: bytes, metadata: dict) -> list[dict]:
        text = content.decode("utf-8")
        return [{
            "content": text,
            "metadata": {**metadata, "type": "markdown"},
        }]


class HTMLParser(DocumentParser):
    def parse(self, content: bytes, metadata: dict) -> list[dict]:
        soup = BeautifulSoup(content, "html.parser")
        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        return [{
            "content": text,
            "metadata": {**metadata, "type": "html"},
        }]


PARSERS: dict[str, DocumentParser] = {
    ".pdf": PDFParser(),
    ".md": MarkdownParser(),
    ".html": HTMLParser(),
    ".htm": HTMLParser(),
}


class IngestionPipeline:
    def __init__(self, embedder, vector_store, guardrails=None):
        self.embedder = embedder
        self.vector_store = vector_store
        self.guardrails = guardrails or []
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=500, chunk_overlap=50,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

    async def ingest_file(self, path: str, content: bytes) -> dict:
        ext = Path(path).suffix.lower()
        parser = PARSERS.get(ext)
        if not parser:
            raise ValueError(f"Unsupported format: {ext}")

        pages = parser.parse(content, {"source": path})
        all_chunks = []

        for page in pages:
            for guard in self.guardrails:
                check = await guard.check_input(page["content"])
                if check.get("pii_detected"):
                    page["content"] = check["sanitized"]

            texts = self.splitter.split_text(page["content"])
            for i, text in enumerate(texts):
                chunk_id = hashlib.md5(
                    f"{path}:{page['metadata'].get('page', 0)}:{i}".encode()
                ).hexdigest()
                all_chunks.append({
                    "id": chunk_id,
                    "text": text,
                    "metadata": {**page["metadata"], "chunk_index": i},
                })

        embeddings = self.embedder.embed([c["text"] for c in all_chunks])
        for chunk, emb in zip(all_chunks, embeddings):
            chunk["embedding"] = emb

        count = await self.vector_store.upsert(all_chunks)
        return {"source": path, "pages": len(pages), "chunks": count}