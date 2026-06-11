
from __future__ import annotations

import sys
from pathlib import Path

# Make `app` importable when run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import settings
from app.embeddings import get_embeddings

KB_DIR = Path(__file__).resolve().parents[1] / "data" / "kb"


def load_docs() -> list[Document]:
    docs: list[Document] = []
    for path in sorted(KB_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = path.stem.replace("_", " ").title()
        docs.append(Document(page_content=text, metadata={"title": title, "source": path.name}))

    # Optional: PDFs
    for path in sorted(KB_DIR.glob("*.pdf")):
        try:
            from langchain_community.document_loaders import PyPDFLoader

            for d in PyPDFLoader(str(path)).load():
                d.metadata.setdefault("title", path.stem.replace("_", " ").title())
                d.metadata.setdefault("source", path.name)
                docs.append(d)
        except Exception as exc:  # noqa: BLE001
            print(f"  ! skipped {path.name}: {exc}")
    return docs


def main() -> None:
    from langchain_community.vectorstores import FAISS

    raw = load_docs()
    if not raw:
        print(f"No documents found in {KB_DIR}. Add .md/.pdf files and retry.")
        return

    splitter = RecursiveCharacterTextSplitter(chunk_size=600, chunk_overlap=100)
    chunks = splitter.split_documents(raw)
    print(f"Loaded {len(raw)} docs -> {len(chunks)} chunks.")

    store = FAISS.from_documents(chunks, get_embeddings())

    index_dir = Path(settings.faiss_index_path)
    index_dir.mkdir(parents=True, exist_ok=True)
    store.save_local(str(index_dir))
    print(f"Saved FAISS index ({len(chunks)} chunks) to {index_dir}. Done.")


if __name__ == "__main__":
    main()
