"""
Document chunking module.

This module loads documents marked with always_load=false
and splits them into fixed-size chunks.
"""

import json
from pathlib import Path

from config import CHUNK_SIZE, CHUNK_OVERLAP


def load_and_chunk_documents():
    knowledge_path = Path(__file__).parent / "knowledge"

    chunks = []

    # Only these folders use a registry.json + chunking flow.
    folders_to_process = [
        knowledge_path / "facts",
        knowledge_path / "procedures"
    ]

    for folder_path in folders_to_process:
        registry_path = folder_path / "registry.json"

        with open(registry_path, "r", encoding="utf-8") as file:
            documents = json.load(file)

        for document in documents:

            if document["always_load"] is not False:
                continue

            document_id = document["id"]

            document_path = folder_path / f"{document_id}.md"

            content = document_path.read_text(encoding="utf-8")

            # Distance between the start of two consecutive chunks.
            # With overlap, each new chunk repeats the last
            # CHUNK_OVERLAP characters of the previous chunk.
            step_size = CHUNK_SIZE - CHUNK_OVERLAP

            if step_size < 1:
                step_size = CHUNK_SIZE

            chunk_index = 0

            for start_position in range(0, len(content), step_size):
                chunk_content = content[
                    start_position:start_position + CHUNK_SIZE
                ]

                if not chunk_content:
                    continue

                chunks.append({
                    "document_id": document_id,
                    "chunk_index": chunk_index,
                    "content": chunk_content
                })

                chunk_index += 1

                # Reached the end of the document; range() would
                # otherwise produce one more (empty) iteration.
                if start_position + CHUNK_SIZE >= len(content):
                    break

    return chunks

if __name__ == "__main__":
    document_chunks = load_and_chunk_documents()

    print("Numar total de chunk-uri:", len(document_chunks))

    for chunk in document_chunks[:3]:
        print("\n-----------------------------")
        print("Document:", chunk["document_id"])
        print("Chunk index:", chunk["chunk_index"])
        print("Content:")
        print(chunk["content"])
