"""
Application entry point.

This module provides a simple, colored command-line
interface for interacting with the agent.
"""

import sys

from colorama import Fore, Style, init as colorama_init

from agent import Agent
from conversation_context import ConversationContext
from embeddings_client import EmbeddingsClient
from llm_client import LLMClient
from logging_config import setup_logging
from tools.tools import tools

# Some Windows terminals default to a legacy codepage (e.g. cp1252)
# that cannot encode Romanian diacritics, which would otherwise
# crash plain print() calls.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

colorama_init()


def main():
    setup_logging()

    context = ConversationContext()

    llm_client = LLMClient()
    embeddings_client = EmbeddingsClient()

    agent = Agent(
        llm_client=llm_client,
        context=context,
        tools=tools,
        embeddings_client=embeddings_client
    )

    print(
        f"{Fore.CYAN}{Style.BRIGHT}AI Assistant started."
        f"{Style.RESET_ALL} "
        f"{Fore.YELLOW}Type 'exit' to quit.{Style.RESET_ALL}"
    )

    while True:
        user_input = input(
            f"\n{Fore.GREEN}{Style.BRIGHT}You:{Style.RESET_ALL} "
        )

        if user_input.lower() == "exit":
            print(
                f"{Fore.YELLOW}La revedere!{Style.RESET_ALL}"
            )
            break

        response = agent.process_message(user_input)

        print(
            f"\n{Fore.CYAN}{Style.BRIGHT}AI:{Style.RESET_ALL} "
            f"{response}"
        )


if __name__ == "__main__":
    main()
