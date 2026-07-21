import json
import logging
from pathlib import Path

import requests

from config import (
    EMBEDDINGS_MODEL,
    EMBEDDINGS_ENDPOINT,
    EMBEDDINGS_FILE,
    SEMANTIC_SEARCH_TOP_N,
    MIN_SIMILARITY
)

logger = logging.getLogger(__name__)


class EmbeddingsClient:
    def get_embedding(
        self,
        text: str
    ) -> list[float] | None:
        """
        Generates the embedding of a text.

        If the service is unavailable or the response is
        invalid, returns None instead of crashing the app.
        """

        # Don't send empty texts to the API
        if not text or not text.strip():
            logger.error(
                "Eroare embeddings: textul primit este gol."
            )
            return None

        try:
            response = requests.post(
                EMBEDDINGS_ENDPOINT,
                json={
                    "model": EMBEDDINGS_MODEL,
                    "input": text
                },
                timeout=15
            )

            # Raises an error for responses such as
            # 400, 404 or 500
            response.raise_for_status()

        except requests.exceptions.Timeout:
            logger.error(
                "Eroare embeddings: serviciul nu a răspuns "
                "în timpul permis."
            )
            return None

        except requests.exceptions.ConnectionError:
            logger.error(
                "Eroare embeddings: conexiunea cu serviciul "
                "nu a putut fi realizată."
            )
            return None

        except requests.exceptions.HTTPError as error:
            logger.error(
                "Eroare embeddings: API-ul a întors "
                "o eroare HTTP: %s",
                error
            )
            return None

        except requests.exceptions.RequestException as error:
            logger.error(
                "Eroare embeddings: cererea către API "
                "a eșuat: %s",
                error
            )
            return None

        try:
            response_data = response.json()

            embedding = response_data[
                "embeddings"
            ][0]

        except (
            ValueError,
            KeyError,
            IndexError,
            TypeError
        ) as error:
            logger.error(
                "Eroare embeddings: răspunsul primit de la "
                "API are un format invalid: %s",
                error
            )
            return None

        if not isinstance(embedding, list):
            logger.error(
                "Eroare embeddings: embedding-ul primit "
                "nu este o listă."
            )
            return None

        if not embedding:
            logger.error(
                "Eroare embeddings: embedding-ul primit "
                "este gol."
            )
            return None

        if not all(
            isinstance(value, (int, float))
            for value in embedding
        ):
            logger.error(
                "Eroare embeddings: embedding-ul conține "
                "valori care nu sunt numerice."
            )
            return None

        return embedding

    def cosine_similarity(
        self,
        vec1: list[float],
        vec2: list[float]
    ) -> float:
        """
        Computes the similarity between two vectors.
        """

        # Cannot compare empty vectors
        if not vec1 or not vec2:
            return 0.0

        if not all(
            isinstance(value, (int, float))
            for value in vec1
        ):
            logger.warning(
                "Avertisment: primul vector conține "
                "valori care nu sunt numerice."
            )
            return 0.0

        if not all(
            isinstance(value, (int, float))
            for value in vec2
        ):
            logger.warning(
                "Avertisment: al doilea vector conține "
                "valori care nu sunt numerice."
            )
            return 0.0

        if len(vec1) != len(vec2):
            logger.warning(
                "Avertisment: vectorii comparați au "
                "dimensiuni diferite."
            )
            return 0.0

        dot_product = sum(
            a * b for a, b in zip(vec1, vec2)
        )

        magnitude1 = sum(
            a ** 2 for a in vec1
        ) ** 0.5

        magnitude2 = sum(
            b ** 2 for b in vec2
        ) ** 0.5

        # Avoid dividing by zero
        if magnitude1 == 0 or magnitude2 == 0:
            return 0.0

        return dot_product / (
            magnitude1 * magnitude2
        )

    def semantic_search(
        self,
        user_question: str
    ) -> list[dict]:
        """
        Finds the most relevant chunks.

        On error, returns an empty list so the
        application can keep running.
        """

        embeddings_path = (
            Path(__file__).parent / EMBEDDINGS_FILE
        )

        if not embeddings_path.exists():
            logger.error(
                "Eroare retrieval: fișierul %s nu există.",
                EMBEDDINGS_FILE
            )
            return []

        try:
            with open(
                embeddings_path,
                "r",
                encoding="utf-8"
            ) as file:
                stored_chunks = json.load(file)

        except json.JSONDecodeError as error:
            logger.error(
                "Eroare retrieval: fișierul embeddings "
                "nu conține JSON valid: %s",
                error
            )
            return []

        except OSError as error:
            logger.error(
                "Eroare retrieval: fișierul embeddings "
                "nu a putut fi citit: %s",
                error
            )
            return []

        if not isinstance(stored_chunks, list):
            logger.error(
                "Eroare retrieval: conținutul fișierului "
                "embeddings trebuie să fie o listă."
            )
            return []

        question_embedding = self.get_embedding(
            user_question
        )

        # Retrieval is best-effort: if the embeddings service is
        # down, keep the app running without knowledge-base context.
        if question_embedding is None:
            logger.warning(
                "Retrieval indisponibil. Aplicația va continua "
                "fără informații din baza de cunoștințe."
            )
            return []

        all_results = []

        for chunk in stored_chunks:
            try:
                document_id = chunk["document_id"]
                chunk_index = chunk["chunk_index"]
                content = chunk["content"]
                stored_embedding = chunk["embedding"]

            except (KeyError, TypeError):
                logger.warning(
                    "Avertisment: un chunk invalid "
                    "a fost ignorat."
                )
                continue

            if not isinstance(stored_embedding, list):
                logger.warning(
                    "Avertisment: embedding invalid pentru "
                    "%s, chunk %s.",
                    document_id,
                    chunk_index
                )
                continue

            if not isinstance(content, str) or not content.strip():
                logger.warning(
                    "Avertisment: conținut invalid pentru "
                    "%s, chunk %s.",
                    document_id,
                    chunk_index
                )
                continue

            similarity = self.cosine_similarity(
                question_embedding,
                stored_embedding
            )

            all_results.append({
                "document_id": document_id,
                "chunk_index": chunk_index,
                "similarity": similarity,
                "content": content
            })

        all_results.sort(
            key=lambda result: result["similarity"],
            reverse=True
        )

        top_scores = ", ".join(
            f"{result['document_id']}#{result['chunk_index']}="
            f"{round(result['similarity'], 4)}"
            for result in all_results[:5]
        )

        logger.debug(
            "Cele mai bune scoruri de similarity "
            "(prag MIN_SIMILARITY=%s): %s",
            MIN_SIMILARITY,
            top_scores
        )

        filtered_results = [
            result
            for result in all_results
            if result["similarity"] >= MIN_SIMILARITY
        ]

        return filtered_results[
            :SEMANTIC_SEARCH_TOP_N
        ]


if __name__ == "__main__":
    from logging_config import setup_logging

    setup_logging()

    client = EmbeddingsClient()

    question = "Vreau să încep o aventură."

    results = client.semantic_search(question)

    print("\nÎntrebare:", question)
    print("Număr rezultate:", len(results))

    for result in results:
        print("\n-----------------------------")
        print("Document:", result["document_id"])
        print("Chunk index:", result["chunk_index"])
        print(
            "Similarity:",
            round(result["similarity"], 4)
        )
        print("Content:")
        print(result["content"])
