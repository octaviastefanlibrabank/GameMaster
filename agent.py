"""
Core agent orchestration.

The agent coordinates communication between
the conversation context and the language model.
"""

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from utils import count_tokens

logger = logging.getLogger(__name__)

# Maximum number of tool-call rounds allowed for a single
# user message, so the model cannot loop on tools forever.
MAX_TOOL_ROUNDS = 5


class Agent:
    def __init__(
        self,
        llm_client,
        context,
        tools=None,
        embeddings_client=None
    ):
        self.llm_client = llm_client
        self.context = context

        # Convert the tool list into a dict so a tool
        # can be looked up quickly by name.
        self.tools = {
            tool.name: tool
            for tool in tools
        } if tools else {}

        # Client used for semantic search.
        self.embeddings_client = embeddings_client

    def _serialize_tool_result(
        self,
        result
    ):
        """
        Converts a tool result into text.

        Dicts and lists are serialized to JSON so the
        model can interpret the result more easily.
        """

        if isinstance(
            result,
            (dict, list)
        ):
            return json.dumps(
                result,
                ensure_ascii=False,
                default=str
            )

        return str(result)

    def _execute_single_tool_call(
        self,
        tool_call
    ):
        """
        Executes a single tool call requested by the model
        and returns the corresponding "tool" message.

        This method never raises: any error is turned into
        a fallback result, so it is safe to run concurrently
        for multiple tool calls.
        """

        tool_name = "necunoscut"
        tool_id = "unknown"

        try:
            # Each tool call must be a dict.
            if not isinstance(tool_call, dict):
                raise TypeError(
                    "Tool call-ul nu este un dicționar."
                )

            tool_id = tool_call.get(
                "id",
                "unknown"
            )

            function_data = tool_call.get(
                "function"
            )

            if not isinstance(function_data, dict):
                raise ValueError(
                    "Tool call-ul nu conține "
                    "informații valide despre funcție."
                )

            tool_name = function_data.get(
                "name"
            )

            if (
                not isinstance(tool_name, str)
                or not tool_name.strip()
            ):
                raise ValueError(
                    "Numele tool-ului lipsește "
                    "sau este invalid."
                )

            tool_name = tool_name.strip()

            arguments = function_data.get(
                "arguments",
                {}
            )

            # The model usually sends the arguments
            # as a JSON-encoded string.
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(
                        arguments
                    )

                except json.JSONDecodeError as error:
                    logger.error(
                        "Argumente JSON invalide pentru "
                        "tool-ul '%s': %s",
                        tool_name,
                        error
                    )

                    return {
                        "role": "tool",
                        "tool_call_id": tool_id,
                        "content": (
                            f"Tool-ul '{tool_name}' nu a putut "
                            "fi executat deoarece argumentele "
                            "sunt invalide."
                        )
                    }

            logger.info(
                "TOOL APELAT: %s cu argumentele: %s",
                tool_name,
                arguments
            )

            tool = self.tools.get(
                tool_name
            )

            if tool is None:
                logger.warning(
                    "Fallback tool: tool-ul '%s' nu există.",
                    tool_name
                )

                result = {
                    "success": False,
                    "error": (
                        f"Tool-ul '{tool_name}' "
                        "nu este disponibil."
                    ),
                    "fallback": (
                        "Continuă fără acest tool "
                        "și nu inventa rezultatul."
                    )
                }

            elif not isinstance(arguments, dict):
                result = {
                    "success": False,
                    "error": (
                        f"Tool-ul '{tool_name}' a primit "
                        "argumente într-un format invalid."
                    )
                }

            else:
                try:
                    result = tool.callback(
                        **arguments
                    )

                    logger.info(
                        "REZULTAT TOOL '%s': %s",
                        tool_name,
                        result
                    )

                except TypeError as error:
                    logger.error(
                        "Argumente greșite pentru tool-ul "
                        "'%s': %s",
                        tool_name,
                        error
                    )

                    result = {
                        "success": False,
                        "error": (
                            f"Tool-ul '{tool_name}' nu a putut "
                            "fi executat deoarece argumentele "
                            "primite nu sunt corecte."
                        ),
                        "details": str(error)
                    }

                except Exception as error:
                    logger.error(
                        "Eroare la executarea tool-ului "
                        "'%s': %s: %s",
                        tool_name,
                        type(error).__name__,
                        error
                    )

                    result = {
                        "success": False,
                        "error": (
                            f"Tool-ul '{tool_name}' nu a putut "
                            "fi executat."
                        ),
                        "fallback": (
                            "Continuă fără rezultatul tool-ului "
                            "și nu inventa date."
                        )
                    }

        except (
            TypeError,
            ValueError,
            KeyError
        ) as error:
            logger.error(
                "Eroare în structura tool call-ului: %s: %s",
                type(error).__name__,
                error
            )

            result = {
                "success": False,
                "error": (
                    "Cererea de executare a tool-ului "
                    "are un format invalid."
                ),
                "fallback": (
                    "Continuă fără tool și nu inventa "
                    "rezultatul."
                )
            }

        except Exception as error:
            logger.error(
                "Eroare neașteptată la procesarea tool-ului: "
                "%s: %s",
                type(error).__name__,
                error
            )

            result = {
                "success": False,
                "error": (
                    "Tool-ul nu a putut fi procesat din "
                    "cauza unei erori neașteptate."
                )
            }

        return {
            "role": "tool",
            "tool_call_id": tool_id,
            "content": self._serialize_tool_result(
                result
            )
        }

    def _handle_tool_calls(
        self,
        tool_calls
    ):
        """
        Executes the tools requested by the model.

        Independent tool calls are executed concurrently
        using a thread pool, since they are typically I/O
        bound (network requests, file reads). Results are
        returned in the same order as the requested calls.

        If a tool is missing, receives invalid arguments,
        or raises an error, the application keeps running.
        """

        # Check that tool_calls has the expected format.
        if not isinstance(tool_calls, list):
            logger.error(
                "Eroare tool calls: valoarea primită "
                "nu este o listă."
            )
            return []

        if not tool_calls:
            return []

        with ThreadPoolExecutor(
            max_workers=min(
                len(tool_calls),
                8
            )
        ) as executor:
            results = list(
                executor.map(
                    self._execute_single_tool_call,
                    tool_calls
                )
            )

        return results

    def _select_context_within_budget(
        self,
        chunks,
        max_tokens=1000,
        minimum_chunks=2
    ):
        """
        Selects only the relevant chunks that fit
        within the maximum token budget.

        This 1000-token limit applies only to the
        information added through retrieval, not to
        the whole conversation.
        """

        # Guard against invalid retrieval results.
        if not isinstance(chunks, list):
            logger.error(
                "Eroare context: rezultatele Retrieval "
                "nu sunt o listă."
            )
            return []

        selected_chunks = []
        used_tokens = 0
        seen_contents = set()

        for chunk in chunks:
            # Skip elements that are not dicts.
            if not isinstance(chunk, dict):
                logger.warning(
                    "Avertisment: un rezultat Retrieval invalid "
                    "a fost ignorat."
                )
                continue

            content = chunk.get(
                "content",
                ""
            )

            if not isinstance(content, str):
                logger.warning(
                    "Avertisment: un chunk cu content invalid "
                    "a fost ignorat."
                )
                continue

            content = content.strip()

            # Skip chunks with no content.
            if not content:
                continue

            # Skip duplicate chunks.
            if content in seen_contents:
                continue

            try:
                chunk_tokens = count_tokens(
                    content
                )

            except Exception as error:
                logger.error(
                    "Eroare la numărarea tokenilor unui chunk: "
                    "%s: %s",
                    type(error).__name__,
                    error
                )
                continue

            # Always keep the first two relevant chunks.
            if len(selected_chunks) < minimum_chunks:
                selected_chunks.append(
                    chunk
                )

                seen_contents.add(
                    content
                )

                used_tokens += chunk_tokens
                continue

            # After the first two, respect the token budget.
            if (
                used_tokens + chunk_tokens
                > max_tokens
            ):
                break

            selected_chunks.append(
                chunk
            )

            seen_contents.add(
                content
            )

            used_tokens += chunk_tokens

        logger.info(
            "Chunk-uri găsite inițial: %d | "
            "injectate: %d | tokeni folosiți: %d",
            len(chunks),
            len(selected_chunks),
            used_tokens
        )

        return selected_chunks

    def _create_retrieval_fallback_message(
        self,
        reason
    ):
        """
        Builds the fallback instructions used when retrieval
        is unavailable or finds no results.
        """

        logger.info(
            "FALLBACK RETRIEVAL ACTIVAT: %s",
            reason
        )

        return {
            "role": "system",
            "content": (
                "Nu au fost găsite informații relevante în baza "
                "de cunoștințe pentru mesajul curent.\n"
                "Continuă folosind doar System Prompt-ul principal, "
                "istoricul conversației și eventualele rezultate "
                "ale tool-urilor.\n"
                "Nu inventa reguli, obiecte, evenimente sau informații "
                "concrete care nu au fost stabilite.\n"
                "Dacă lipsesc informații esențiale, adresează o singură "
                "întrebare scurtă de clarificare.\n"
                "Pentru cereri generale sau creative care nu necesită "
                "informații din baza de cunoștințe, răspunde normal."
            )
        }

    def _create_retrieval_message(
        self,
        user_message
    ):
        """
        Looks up relevant information in the knowledge base.

        If retrieval fails, returns a fallback message.
        """

        if self.embeddings_client is None:
            return self._create_retrieval_fallback_message(
                "EmbeddingsClient nu este configurat."
            )

        try:
            relevant_chunks = (
                self.embeddings_client.semantic_search(
                    user_message
                )
            )

        except Exception as error:
            logger.error(
                "Eroare Retrieval neașteptată: %s: %s",
                type(error).__name__,
                error
            )

            return self._create_retrieval_fallback_message(
                "Semantic Search a produs o eroare."
            )

        # Check the result format.
        if not isinstance(relevant_chunks, list):
            return self._create_retrieval_fallback_message(
                "Semantic Search a returnat un format invalid."
            )

        # Apply the cost optimization.
        relevant_chunks = (
            self._select_context_within_budget(
                relevant_chunks,
                max_tokens=1000,
                minimum_chunks=2
            )
        )

        if not relevant_chunks:
            return self._create_retrieval_fallback_message(
                "Nu există chunk-uri suficient de relevante."
            )

        context_parts = []

        for chunk in relevant_chunks:
            if not isinstance(chunk, dict):
                continue

            document_id = chunk.get(
                "document_id",
                "unknown"
            )

            chunk_index = chunk.get(
                "chunk_index",
                "unknown"
            )

            similarity = chunk.get(
                "similarity",
                0.0
            )

            content = chunk.get(
                "content",
                ""
            )

            # Avoid the error raised by :.4f
            # when similarity is not a number.
            if not isinstance(
                similarity,
                (int, float)
            ):
                similarity = 0.0

            if not isinstance(content, str):
                continue

            content = content.strip()

            if not content:
                continue

            context_part = (
                f"Document: {document_id}\n"
                f"Chunk index: {chunk_index}\n"
                f"Similarity: {similarity:.4f}\n"
                f"Content:\n{content}"
            )

            context_parts.append(
                context_part
            )

        if not context_parts:
            return self._create_retrieval_fallback_message(
                "Chunk-urile găsite au un format invalid."
            )

        retrieved_context = "\n\n---\n\n".join(
            context_parts
        )

        logger.debug(
            "CONTEXT GĂSIT PRIN SEMANTIC SEARCH:\n%s",
            retrieved_context
        )

        return {
            "role": "system",
            "content": (
                "Mai jos sunt informații relevante găsite în baza "
                "de cunoștințe.\n"
                "Folosește aceste informații numai dacă sunt relevante "
                "pentru cererea utilizatorului.\n"
                "Nu inventa informații concrete care nu apar în context.\n\n"
                f"{retrieved_context}"
            )
        }

    def _inject_retrieval_context(
        self,
        messages,
        retrieval_message
    ):
        """
        Temporarily injects the retrieval context or the
        fallback message into the request sent to the model.

        Removes empty tool_calls fields, since the API
        does not accept them.
        """

        if not isinstance(messages, list):
            logger.error(
                "Eroare context: istoricul conversației "
                "nu este o listă."
            )
            messages = []

        messages_with_context = []

        for original_message in messages:
            if not isinstance(original_message, dict):
                logger.warning(
                    "Avertisment: un mesaj invalid "
                    "din istoric a fost ignorat."
                )
                continue

            # Make a copy so we don't modify
            # the conversation history directly.
            clean_message = original_message.copy()

            # The API does not accept "tool_calls": [].
            if clean_message.get("tool_calls") == []:
                clean_message.pop(
                    "tool_calls",
                    None
                )

            messages_with_context.append(
                clean_message
            )

        if retrieval_message is not None:
            # Position 0 is the main system prompt.
            # The retrieval context is inserted right after it.
            messages_with_context.insert(
                1,
                retrieval_message
            )

        return messages_with_context

    def _generate_response_safely(
        self,
        messages
    ):
        """
        Sends the request to the model and validates the response.

        Returns None if the model does not respond or if the
        response has an invalid format.
        """

        try:
            response = self.llm_client.generate_response(
                messages,
                tools=list(
                    self.tools.values()
                )
            )

        except Exception as error:
            logger.error(
                "Eroare la comunicarea cu modelul: %s: %s",
                type(error).__name__,
                error
            )
            return None

        if not isinstance(response, dict):
            logger.error(
                "Eroare model: răspunsul primit "
                "nu este un dicționar."
            )
            return None

        message = response.get(
            "message"
        )

        if not isinstance(message, dict):
            logger.error(
                "Eroare model: răspunsul nu conține "
                "un mesaj valid."
            )
            return None

        message_text = message.get(
            "content",
            ""
        )

        if message_text is None:
            message_text = ""

        if not isinstance(message_text, str):
            logger.error(
                "Eroare model: content-ul mesajului "
                "nu este text."
            )
            return None

        tool_calls = message.get(
            "tool_calls",
            []
        )

        if tool_calls is None:
            tool_calls = []

        if not isinstance(tool_calls, list):
            logger.error(
                "Eroare model: tool_calls nu este o listă."
            )
            return None

        message["content"] = message_text

        # Only keep the key when there is
        # at least one tool call.
        if tool_calls:
            message["tool_calls"] = tool_calls

        else:
            message.pop(
                "tool_calls",
                None
            )

        return message

    def process_message(
        self,
        user_message
    ):
        """
        Processes the user's message.

        On an unexpected error, returns a friendly message
        instead of crashing the application.
        """

        # Validate the user's message.
        if not isinstance(user_message, str):
            return (
                "Mesajul introdus trebuie să fie text."
            )

        user_message = user_message.strip()

        if not user_message:
            return (
                "Te rog să introduci un mesaj."
            )

        start_time = time.perf_counter()

        try:
            # 1. Compress the old conversation before
            # adding the current user message.
            self.context.compress_history(
                self.llm_client
            )

            # 2. Add the current user message.
            self.context.add_message({
                "role": "user",
                "content": user_message
            })

            # 3. Look up relevant information
            # or build the fallback message.
            retrieval_message = (
                self._create_retrieval_message(
                    user_message
                )
            )

            # 4. Get the conversation history.
            conversation_messages = (
                self.context.get_history()
            )

            # 5. Temporarily inject the retrieval context.
            messages = (
                self._inject_retrieval_context(
                    conversation_messages,
                    retrieval_message
                )
            )

            # 6. Count the tokens of the first request.
            try:
                self.context.update_input_tokens(
                    messages
                )

            except Exception as error:
                logger.error(
                    "Eroare la numărarea tokenilor de input: "
                    "%s: %s",
                    type(error).__name__,
                    error
                )

            # 7. Send the messages to the model.
            message = self._generate_response_safely(
                messages
            )

            if message is None:
                fallback_text = (
                    "Serviciul AI nu este disponibil momentan "
                    "sau a returnat un răspuns invalid. "
                    "Te rog să încerci din nou."
                )

                try:
                    self.context.add_message({
                        "role": "assistant",
                        "content": fallback_text
                    })

                except Exception:
                    pass

                return fallback_text

            # 8. Get the generated text.
            message_text = message.get(
                "content",
                ""
            )

            # 9. Count the generated tokens.
            try:
                self.context.update_output_tokens(
                    message_text
                )

            except Exception as error:
                logger.error(
                    "Eroare la numărarea tokenilor de output: "
                    "%s: %s",
                    type(error).__name__,
                    error
                )

            # 10. Check whether the model requested a tool.
            tool_calls = message.get(
                "tool_calls",
                []
            )

            # Repeat as long as the model keeps requesting
            # tools, up to MAX_TOOL_ROUNDS rounds. This lets
            # the model chain several tool calls (e.g. resolve
            # an action, then look up a rule) before giving
            # the final answer, instead of being limited to a
            # single tool round.
            tool_round = 0

            while tool_calls and tool_round < MAX_TOOL_ROUNDS:
                tool_round += 1

                # Add the tool request to the history.
                self.context.add_message(
                    message
                )

                # Execute the requested tools.
                tool_results = (
                    self._handle_tool_calls(
                        tool_calls
                    )
                )

                # Add the tool results to the history.
                for result in tool_results:
                    self.context.add_message(
                        result
                    )

                # Get the updated history.
                conversation_messages = (
                    self.context.get_history()
                )

                # Inject the same retrieval context again.
                messages = (
                    self._inject_retrieval_context(
                        conversation_messages,
                        retrieval_message
                    )
                )

                # Count the tokens of the next request.
                try:
                    self.context.update_input_tokens(
                        messages
                    )

                except Exception as error:
                    logger.error(
                        "Eroare la numărarea tokenilor: %s: %s",
                        type(error).__name__,
                        error
                    )

                # Ask the model for the next step,
                # after the tool has been executed.
                next_message = (
                    self._generate_response_safely(
                        messages
                    )
                )

                if next_message is None:
                    fallback_text = (
                        "Tool-ul a fost procesat, dar modelul "
                        "nu a putut genera răspunsul final. "
                        "Te rog să încerci din nou."
                    )

                    self.context.add_message({
                        "role": "assistant",
                        "content": fallback_text
                    })

                    return fallback_text

                message = next_message

                message_text = message.get(
                    "content",
                    ""
                )

                try:
                    self.context.update_output_tokens(
                        message_text
                    )

                except Exception as error:
                    logger.error(
                        "Eroare la numărarea tokenilor finali: "
                        "%s: %s",
                        type(error).__name__,
                        error
                    )

                tool_calls = message.get(
                    "tool_calls",
                    []
                )

            # If the model still wants to call tools after
            # MAX_TOOL_ROUNDS rounds, stop instead of looping
            # forever and return a friendly fallback.
            if tool_calls:
                logger.warning(
                    "Limita de %d runde de tool-uri a fost "
                    "atinsă fără un răspuns final.",
                    MAX_TOOL_ROUNDS
                )

                fallback_text = (
                    "Am folosit mai multe tool-uri, dar nu am "
                    "reușit să generez un răspuns final. Te rog "
                    "să încerci din nou sau să reformulezi cererea."
                )

                self.context.add_message({
                    "role": "assistant",
                    "content": fallback_text
                })

                return fallback_text

            # 11. Add the final answer to the history.
            self.context.add_message(
                message
            )

            # 12. Compute and log the cost.
            try:
                total_cost = (
                    self.context.calculate_total_cost()
                )

                logger.info(
                    "Total input tokens: %d | "
                    "output tokens: %d | cost estimat: %.6f",
                    self.context.input_tokens,
                    self.context.output_tokens,
                    total_cost
                )

            except Exception as error:
                logger.error(
                    "Eroare la calcularea costului: %s: %s",
                    type(error).__name__,
                    error
                )

            # 13. Return the final answer.
            return message.get(
                "content",
                ""
            ) or ""

        except Exception as error:
            logger.error(
                "Eroare neașteptată în Agent.process_message: "
                "%s: %s",
                type(error).__name__,
                error
            )

            return (
                "A apărut o eroare neașteptată, "
                "dar aplicația nu s-a oprit. "
                "Te rog să încerci din nou."
            )

        finally:
            elapsed_seconds = (
                time.perf_counter() - start_time
            )

            self.context.update_response_time(
                elapsed_seconds
            )

            logger.info(
                "Timp de răspuns: %.3fs",
                elapsed_seconds
            )
