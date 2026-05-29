# ============================================================
# rag_setup.py
# Builds ChromaDB ONCE at startup in main.py
# Agents just search — no rebuilding every run
# Only rebuilds if docs folder changes
# ============================================================

import os
import glob
import hashlib
import json

CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma_db")
DOCS_PATH   = os.getenv("DOCS_PATH",   "./docs")
HASH_FILE   = f"{CHROMA_PATH}/docs_hash.json"


def get_docs_hash() -> str:
    """Fingerprint of docs folder — changes if files added/modified."""
    files = sorted(glob.glob(f"{DOCS_PATH}/**/*.*", recursive=True))
    if not files:
        return "empty"
    hasher = hashlib.md5()
    for f in files:
        hasher.update(f.encode())
        hasher.update(str(os.path.getmtime(f)).encode())
    return hasher.hexdigest()


def build_rag():
    """
    Build ChromaDB once and reuse across all runs.
    Returns vector store ready to search.
    """
    # Use official langchain imports
    from langchain_huggingface import HuggingFaceEmbeddings
    from langchain_chroma import Chroma

    embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")

    # Check if docs changed since last build
    current_hash = get_docs_hash()
    saved_hash   = ""

    if os.path.exists(HASH_FILE):
        try:
            with open(HASH_FILE, "r") as f:
                saved_hash = json.load(f).get("hash", "")
        except:
            pass

    # Reuse existing ChromaDB if docs unchanged
    if current_hash == saved_hash and os.path.exists(CHROMA_PATH):
        print("  ✅ RAG: Reusing existing ChromaDB (docs unchanged)")
        return Chroma(persist_directory=CHROMA_PATH, embedding_function=embeddings)

    # Rebuild ChromaDB
    print("  🔄 RAG: Building ChromaDB from docs...")
    files = [
        f for f in glob.glob(f"{DOCS_PATH}/**/*.*", recursive=True)
        if f.endswith((".pdf", ".txt", ".md", ".docx"))
    ]

    if not files:
        print("  ⚠️  RAG: No documents in /docs — add PDFs or TXTs for richer reports")
        os.makedirs(CHROMA_PATH, exist_ok=True)
        return Chroma(persist_directory=CHROMA_PATH, embedding_function=embeddings)

    from langchain_community.document_loaders import (
    TextLoader,
    PyPDFLoader,
    Docx2txtLoader
)
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    all_docs = []
    for filepath in files:
        try:
            if filepath.endswith(".pdf"):
                loader = PyPDFLoader(filepath)
            elif filepath.endswith(".docx"):
                loader = Docx2txtLoader(filepath)
            else:
                loader = TextLoader(filepath, encoding="utf-8")
            all_docs.extend(loader.load())
            print(f"  📄 Loaded: {os.path.basename(filepath)}")
        except Exception as e:
            print(f"  ⚠️  Skipped {os.path.basename(filepath)}: {e}")

    chunk_size    = int(os.getenv("CHUNK_SIZE",    "500"))
    chunk_overlap = int(os.getenv("CHUNK_OVERLAP", "100"))

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " "],
    )
    chunks = splitter.split_documents(all_docs)
    print(f"  ✅ RAG: {len(chunks)} chunks from {len(all_docs)} documents")

    db = Chroma.from_documents(chunks, embeddings, persist_directory=CHROMA_PATH)

    os.makedirs(CHROMA_PATH, exist_ok=True)
    with open(HASH_FILE, "w") as f:
        json.dump({"hash": current_hash}, f)

    return db
