"""
Generates embeddings for document chunks
and saves them into a JSON file.
"""

import json
import logging
from pathlib import Path

from config import EMBEDDINGS_FILE
from document_chunker import load_and_chunk_documents
from embeddings_client import EmbeddingsClient

logger = logging.getLogger(__name__)


def generate_and_save_embeddings():
    output_path = Path(__file__).parent / EMBEDDINGS_FILE

    # Regeneration is manual: if documents in knowledge/ change,
    # this file must be deleted (or regenerated explicitly) for
    # the index to catch up, otherwise stale chunks keep being
    # used for retrieval.
    if output_path.exists():
        logger.info(
            "Fisierul embeddings.json exista deja. "
            "Embeddings nu vor fi regenerate."
        )

        with open(output_path, "r", encoding="utf-8") as file:
            return json.load(file)

    chunks = load_and_chunk_documents()

    embeddings_client = EmbeddingsClient()

    results = []

    logger.info("Numar total de chunk-uri: %d", len(chunks))

    for index, chunk in enumerate(chunks, start=1):
        logger.info(
            "Generez embedding %d/%d",
            index,
            len(chunks)
        )

        embedding = embeddings_client.get_embedding(
            chunk["content"]
        )

        result = {
            "document_id": chunk["document_id"],
            "chunk_index": chunk["chunk_index"],
            "content": chunk["content"],
            "embedding": embedding
        }

        results.append(result)

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(
            results,
            file,
            ensure_ascii=False,
            indent=2
        )

    logger.info("Embeddings au fost salvate în: %s", output_path)

    return results


if __name__ == "__main__":
    from logging_config import setup_logging

    setup_logging()

    generated_embeddings = generate_and_save_embeddings()

    print("Numar total de rezultate:", len(generated_embeddings))

    if generated_embeddings:
        first_result = generated_embeddings[0]

        print("Primul document:", first_result["document_id"])
        print("Primul chunk:", first_result["chunk_index"])
        print(
            "Dimensiunea embedding-ului:",
            len(first_result["embedding"])
        )
