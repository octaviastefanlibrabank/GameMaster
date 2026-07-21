"""
Conversation memory management.

This module is responsible for storing and retrieving
messages exchanged between the user and the AI assistant.
"""

import json
import logging
from pathlib import Path

from utils import count_tokens
from config import (
    INPUT_TOKEN_PRICE_PER_MILLION,
    OUTPUT_TOKEN_PRICE_PER_MILLION
)

logger = logging.getLogger(__name__)


# Maximum size of the conversation context.
# The system prompt alone is already over 4500 tokens,
# so 5000 was too low a limit.
DEFAULT_MAX_CONTEXT_TOKENS = 10000

# Number of recent messages kept in full
# when the conversation is compressed.
DEFAULT_KEEP_LAST_MESSAGES = 6


class ConversationContext:
    def __init__(self):
        self.messages = [
            self.assemble_system_prompt()
        ]

        # Count the tokens of the full system prompt separately
        self.system_prompt_tokens = count_tokens(
            self.messages[0]["content"]
        )

        logger.info(
            "Tokeni System Prompt: %d",
            self.system_prompt_tokens
        )

        # Tokens accumulated over the whole conversation
        self.input_tokens = 0
        self.output_tokens = 0

        # Number of compressions performed
        self.compression_count = 0

        # Response latency, in seconds
        self.last_response_time = 0.0
        self.total_response_time = 0.0
        self.response_count = 0

    def assemble_system_prompt(self):
        """
        Builds the system prompt from the files in
        prompts, facts and procedures.
        """

        knowledge_path = (
            Path(__file__).parent
            / "knowledge"
        )

        sections = []

        # 1. Load all documents from prompts
        prompts_path = knowledge_path / "prompts"

        for file_path in prompts_path.glob("*.md"):
            content = file_path.read_text(
                encoding="utf-8"
            )

            logger.debug(
                "Prompt %s: %d tokeni",
                file_path.name,
                count_tokens(content)
            )

            # e.g. game_master_identity -> Game Master Identity
            title = (
                file_path.stem
                .replace("_", " ")
                .title()
            )

            section = (
                f"# {title}\n\n"
                f"{content}"
            )

            sections.append(section)

        # 2. Load documents from facts
        # with always_load = true
        facts_sections = (
            self.load_registry_documents(
                knowledge_path / "facts"
            )
        )

        sections.extend(
            facts_sections
        )

        # 3. Load documents from procedures
        # with always_load = true
        procedures_sections = (
            self.load_registry_documents(
                knowledge_path / "procedures"
            )
        )

        sections.extend(
            procedures_sections
        )

        # 4. Join all sections into a single text
        final_system_prompt = "\n\n".join(
            sections
        )

        return {
            "role": "system",
            "content": final_system_prompt
        }

    def load_registry_documents(
        self,
        directory_path
    ):
        """
        Loads the documents that have
        always_load = true in registry.json.
        """

        sections = []

        registry_path = (
            directory_path
            / "registry.json"
        )

        with open(
            registry_path,
            "r",
            encoding="utf-8"
        ) as file:
            documents = json.load(file)

        for document in documents:

            # "is not True" also skips documents where the
            # key is missing, not just always_load: false.
            if document["always_load"] is not True:
                continue

            document_id = document["id"]
            document_name = document["name"]

            document_path = (
                directory_path
                / f"{document_id}.md"
            )

            content = document_path.read_text(
                encoding="utf-8"
            )

            logger.debug(
                "Document %s/%s: %d tokeni",
                directory_path.name,
                document_path.name,
                count_tokens(content)
            )

            section = (
                f"# {document_name}\n\n"
                f"{content}"
            )

            sections.append(section)

        return sections

    def get_current_context_tokens(self):
        """
        Computes how many tokens the conversation
        history currently occupies.
        """

        messages_text = json.dumps(
            self.messages,
            ensure_ascii=False,
            default=str
        )

        return count_tokens(
            messages_text
        )

    def needs_compression(
        self,
        max_context_tokens=DEFAULT_MAX_CONTEXT_TOKENS
    ):
        """
        Checks whether the history has reached
        the configured limit.
        """

        current_tokens = (
            self.get_current_context_tokens()
        )

        logger.debug(
            "Tokeni context curent: %d / %d",
            current_tokens,
            max_context_tokens
        )

        return (
            current_tokens
            >= max_context_tokens
        )

    def limit_text_tokens(
        self,
        text,
        max_tokens=180
    ):
        """
        Shortens a text so it does not exceed
        the maximum token limit.

        Gradually removes words from the end.
        """

        if not isinstance(text, str):
            return ""

        words = text.split()

        while (
            words
            and count_tokens(" ".join(words)) > max_tokens
        ):
            # Remove 10 words at a time from the end
            words = words[:-10]

        return " ".join(words)

    def compress_history(
        self,
        llm_client,
        max_context_tokens=DEFAULT_MAX_CONTEXT_TOKENS,
        keep_last_messages=DEFAULT_KEEP_LAST_MESSAGES
    ):
        """
        Summarizes old messages when the conversation
        history grows too large.

        The system prompt is preserved.
        The most recent messages are kept in full.
        Old messages are replaced with a short summary.
        """

        # If we have not reached the limit,
        # there is nothing to compress
        if not self.needs_compression(
            max_context_tokens
        ):
            return False

        if (
            not isinstance(keep_last_messages, int)
            or keep_last_messages < 1
        ):
            logger.error(
                "Eroare compresie: keep_last_messages "
                "trebuie să fie un număr pozitiv."
            )
            return False

        tokens_before = (
            self.get_current_context_tokens()
        )

        # The first message is the system prompt
        system_message = self.messages[0]

        # The rest of the messages form the conversation
        conversation_messages = (
            self.messages[1:]
        )

        # If there are too few messages,
        # there is nothing to summarize
        if (
            len(conversation_messages)
            <= keep_last_messages
        ):
            logger.info(
                "Contextul a depășit limita, dar nu există "
                "suficiente mesaje vechi pentru compresie."
            )
            return False

        # Determine the split point between
        # old messages and recent messages
        split_index = max(
            0,
            len(conversation_messages)
            - keep_last_messages
        )

        # A message with role "tool" must stay together
        # with the assistant message that contains its
        # tool_calls. If the recent part starts with a
        # tool result, move the split point back.
        while split_index > 0:
            first_recent_message = (
                conversation_messages[
                    split_index
                ]
            )

            if (
                isinstance(
                    first_recent_message,
                    dict
                )
                and first_recent_message.get(
                    "role"
                ) == "tool"
            ):
                split_index -= 1
                continue

            break

        # If we reached the beginning, all messages must
        # be kept so we don't break the assistant
        # tool_calls -> tool result sequence.
        if split_index == 0:
            logger.info(
                "Compresia nu poate fi realizată momentan: "
                "mesajele recente formează o secvență de "
                "tool-uri care trebuie păstrată complet."
            )
            return False

        # Old messages will be summarized
        old_messages = conversation_messages[
            :split_index
        ]

        # Recent messages are kept in full,
        # including the tool call and its result
        recent_messages = conversation_messages[
            split_index:
        ]

        old_messages_text = json.dumps(
            old_messages,
            ensure_ascii=False,
            indent=2,
            default=str
        )

        old_messages_tokens = count_tokens(
            old_messages_text
        )

        # The summary limit is adapted
        # to the size of the old messages
        summary_token_limit = min(
            180,
            max(
                60,
                old_messages_tokens // 3
            )
        )

        # Build the separate summarization request
        summary_request = [
            {
                "role": "system",
                "content": (
                    "Rezumă foarte concis conversația furnizată.\n"
                    "Păstrează numai informațiile necesare pentru "
                    "continuarea conversației:\n"
                    "- numele și rolurile personajelor;\n"
                    "- obiectivele și obiectele importante;\n"
                    "- deciziile importante;\n"
                    "- starea actuală a aventurii;\n"
                    "- rezultatele importante ale tool-urilor.\n"
                    "Elimină descrierile decorative, repetițiile "
                    "și dialogurile lungi.\n"
                    "Nu inventa informații.\n"
                    "Rezumatul trebuie să aibă maximum "
                    "150 de cuvinte.\n"
                    "Returnează numai rezumatul."
                )
            },
            {
                "role": "user",
                "content": old_messages_text
            }
        ]

        try:
            self.update_input_tokens(
                summary_request
            )

            response = llm_client.generate_response(
                summary_request,
                tools=[]
            )

        except Exception as error:
            logger.error(
                "Eroare la apelarea modelului pentru "
                "compresie: %s: %s",
                type(error).__name__,
                error
            )

            # History remains unchanged
            return False

        if not isinstance(response, dict):
            logger.error(
                "Eroare compresie: răspunsul modelului "
                "nu este un dicționar."
            )
            return False

        message = response.get(
            "message"
        )

        if not isinstance(message, dict):
            logger.error(
                "Eroare compresie: răspunsul modelului "
                "nu conține un mesaj valid."
            )
            return False

        raw_summary = message.get(
            "content",
            ""
        )

        if (
            not isinstance(raw_summary, str)
            or not raw_summary.strip()
        ):
            logger.error(
                "Eroare compresie: modelul nu a generat "
                "un rezumat valid."
            )
            return False

        raw_summary = raw_summary.strip()

        # Cost is computed on the actual model response,
        # before it gets shortened
        self.update_output_tokens(
            raw_summary
        )

        # Shorten the summary if the model
        # did not respect the requested limit
        summary = self.limit_text_tokens(
            raw_summary,
            max_tokens=summary_token_limit
        )

        if not summary:
            logger.error(
                "Eroare compresie: rezumatul a devenit gol."
            )
            return False

        summary_message = {
            "role": "system",
            "content": (
                "Rezumatul conversației anterioare:\n\n"
                f"{summary}"
            )
        }

        # Build the new temporary history
        compressed_messages = [
            system_message,
            summary_message,
            *recent_messages
        ]

        compressed_text = json.dumps(
            compressed_messages,
            ensure_ascii=False,
            default=str
        )

        tokens_after = count_tokens(
            compressed_text
        )

        # If the summary is still too large,
        # shorten it further
        if tokens_after >= tokens_before:
            summary = self.limit_text_tokens(
                summary,
                max_tokens=60
            )

            summary_message = {
                "role": "system",
                "content": (
                    "Rezumatul conversației anterioare:\n\n"
                    f"{summary}"
                )
            }

            compressed_messages = [
                system_message,
                summary_message,
                *recent_messages
            ]

            compressed_text = json.dumps(
                compressed_messages,
                ensure_ascii=False,
                default=str
            )

            tokens_after = count_tokens(
                compressed_text
            )

        # Skip compression if it doesn't reduce the context
        if tokens_after >= tokens_before:
            logger.info(
                "Compresia nu a redus numărul de tokeni. "
                "Istoricul original a fost păstrat. "
                "Tokeni înainte: %d | Tokeni după încercare: %d",
                tokens_before,
                tokens_after
            )

            return False

        self.messages = compressed_messages

        self.compression_count += 1

        logger.info(
            "CONTEXT COMPRIMAT CU SUCCES | "
            "mesaje vechi rezumate: %d | "
            "mesaje recente păstrate: %d | "
            "tokeni înainte: %d | tokeni după: %d | "
            "tokeni economisiți: %d | total compresii: %d",
            len(old_messages),
            len(recent_messages),
            tokens_before,
            tokens_after,
            tokens_before - tokens_after,
            self.compression_count
        )

        return True

    def update_input_tokens(
        self,
        messages
    ):
        """
        Adds the current request's tokens
        to the total input tokens.
        """

        messages_text = json.dumps(
            messages,
            ensure_ascii=False,
            default=str
        )

        current_tokens = count_tokens(
            messages_text
        )

        self.input_tokens += current_tokens

    def update_output_tokens(
        self,
        response_text
    ):
        """
        Adds the current response's tokens
        to the total output tokens.
        """

        response_text = response_text or ""

        current_tokens = count_tokens(
            response_text
        )

        self.output_tokens += current_tokens

    def update_response_time(
        self,
        seconds
    ):
        """
        Records the latency of the last response and
        updates the running total used for the average.
        """

        if not isinstance(seconds, (int, float)) or seconds < 0:
            return

        self.last_response_time = seconds
        self.total_response_time += seconds
        self.response_count += 1

    def get_average_response_time(self):
        """
        Returns the average response latency, in seconds.
        """

        if self.response_count == 0:
            return 0.0

        return (
            self.total_response_time
            / self.response_count
        )

    def get_token_usage(self):
        """
        Returns token usage information
        and the number of compressions performed.
        """

        return {
            "system_prompt_tokens":
                self.system_prompt_tokens,

            "current_context_tokens":
                self.get_current_context_tokens(),

            "input_tokens":
                self.input_tokens,

            "output_tokens":
                self.output_tokens,

            "compression_count":
                self.compression_count
        }

    def calculate_total_cost(self):
        """
        Computes the total estimated cost.
        """

        input_cost = (
            self.input_tokens
            / 1_000_000
            * INPUT_TOKEN_PRICE_PER_MILLION
        )

        output_cost = (
            self.output_tokens
            / 1_000_000
            * OUTPUT_TOKEN_PRICE_PER_MILLION
        )

        return (
            input_cost
            + output_cost
        )

    def add_message(
        self,
        message
    ):
        """
        Appends a message to the history.
        """

        self.messages.append(
            message
        )

    def get_history(self):
        """
        Returns the conversation history.
        """

        return self.messages


if __name__ == "__main__":
    from logging_config import setup_logging

    setup_logging()

    context = ConversationContext()

    system_message = (
        context.get_history()[0]
    )

    print("ROLE:")
    print(
        system_message["role"]
    )

    print("\nSYSTEM PROMPT:")
    print(
        system_message["content"]
    )

    print("\nTOKEN USAGE:")
    print(
        context.get_token_usage()
    )

    print("\nTOTAL COST:")
    print(
        context.calculate_total_cost()
    )
