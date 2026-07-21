"""
LLM integration layer.

This module is responsible for all communication
with the language model.
"""

import logging

from openai import (
    OpenAI,
    APIError,
    APIConnectionError,
    APITimeoutError,
    APIStatusError,
    RateLimitError,
    AuthenticationError,
    BadRequestError
)

from config import (
    MODEL_NAME,
    AZURE_ENDPOINT,
    API_KEY
)

from tools.tool import Tool

logger = logging.getLogger(__name__)


class LLMClient:

    def __init__(self):
        self.client = OpenAI(
            base_url=AZURE_ENDPOINT,
            api_key=API_KEY,

            # Don't wait indefinitely for a response.
            # Long conversations mean bigger requests, which
            # take noticeably longer to answer, so 30s was
            # cutting some of them off right around the limit.
            timeout=60.0,

            # The SDK retries a couple more times if a
            # temporary error occurs (e.g. a dropped
            # connection), before it reaches the app as a
            # user-facing "AI unavailable" error.
            max_retries=3
        )

    def _tool_to_dict(self, tool: Tool):
        """
        Converts a tool into the format expected by the model.
        """

        return {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters
            }
        }

    def _create_error_response(self, user_message):
        """
        Builds a friendly response that can be shown
        directly in the application's interface.
        """

        return {
            "message": {
                "role": "assistant",
                "content": user_message
            },
            "error": True
        }

    def generate_response(self, messages, tools=None, model=None):
        """
        Sends the messages to the model.

        The model parameter allows overriding the default
        model (MODEL_NAME) for a specific call, if needed.

        On a network, API, or format error, the application
        keeps running and returns a friendly message.
        """

        kwargs = {
            "model": model or MODEL_NAME,
            "messages": messages
        }

        if tools:
            kwargs["tools"] = [
                self._tool_to_dict(tool)
                for tool in tools
            ]

        try:
            response = self.client.chat.completions.create(
                **kwargs
            )

        except APITimeoutError as error:
            logger.error(
                "Eroare LLM: serviciul AI nu a răspuns "
                "în timpul permis. Detalii: %s",
                error
            )

            return self._create_error_response(
                "Serviciul AI răspunde prea greu momentan. "
                "Te rog să încerci din nou."
            )

        except APIConnectionError as error:
            logger.error(
                "Eroare LLM: conexiunea cu serviciul AI "
                "nu a putut fi realizată. Detalii: %s",
                error
            )

            return self._create_error_response(
                "Serviciul AI nu este disponibil momentan. "
                "Te rog să încerci din nou."
            )

        except RateLimitError as error:
            logger.error(
                "Eroare LLM: limita de cereri a fost depășită. "
                "Detalii: %s",
                error
            )

            return self._create_error_response(
                "Serviciul AI este foarte solicitat momentan. "
                "Te rog să încerci din nou puțin mai târziu."
            )

        except AuthenticationError as error:
            logger.error(
                "Eroare LLM: autentificarea la serviciul AI "
                "a eșuat. Detalii: %s",
                error
            )

            return self._create_error_response(
                "Serviciul AI nu este configurat corect momentan."
            )

        except BadRequestError as error:
            logger.error(
                "Eroare LLM: cererea trimisă către model "
                "este invalidă. Detalii: %s",
                error
            )

            return self._create_error_response(
                "Cererea nu a putut fi procesată de serviciul AI. "
                "Te rog să o reformulezi."
            )

        except APIStatusError as error:
            logger.error(
                "Eroare LLM: API-ul a întors codul HTTP "
                "%s. Detalii: %s",
                error.status_code,
                error
            )

            return self._create_error_response(
                "Serviciul AI a întâmpinat o problemă. "
                "Te rog să încerci din nou."
            )

        except APIError as error:
            logger.error(
                "Eroare LLM: a apărut o eroare API "
                "neașteptată. Detalii: %s",
                error
            )

            return self._create_error_response(
                "A apărut o problemă la serviciul AI. "
                "Te rog să încerci din nou."
            )

        except Exception as error:
            # Last safety net for an unexpected error,
            # so the application does not crash
            logger.error(
                "Eroare LLM neașteptată: %s: %s",
                type(error).__name__,
                error
            )

            return self._create_error_response(
                "A apărut o problemă neașteptată. "
                "Te rog să încerci din nou."
            )

        if not response.choices:
            logger.error(
                "Eroare LLM: răspunsul nu conține nicio alegere."
            )

            return self._create_error_response(
                "Modelul nu a furnizat un răspuns. "
                "Te rog să încerci din nou."
            )

        try:
            message = response.choices[0].message

            result = {
                "message": {
                    "role": "assistant",
                    "content": message.content
                },
                "error": False
            }

            # Check whether the model wants to use tools
            if getattr(message, "tool_calls", None):

                result["message"]["tool_calls"] = []

                for tool_call in message.tool_calls:
                    result["message"]["tool_calls"].append({
                        "id": tool_call.id,
                        "type": "function",
                        "function": {
                            "name": tool_call.function.name,
                            "arguments": tool_call.function.arguments
                        }
                    })

            # It is valid to have no text when
            # the model requests a tool execution
            has_content = bool(message.content)
            has_tool_calls = bool(
                result["message"].get("tool_calls")
            )

            if not has_content and not has_tool_calls:
                logger.error(
                    "Eroare LLM: mesajul primit este gol."
                )

                return self._create_error_response(
                    "Modelul nu a furnizat un răspuns valid. "
                    "Te rog să încerci din nou."
                )

            return result

        except (
            AttributeError,
            KeyError,
            IndexError,
            TypeError
        ) as error:
            logger.error(
                "Eroare LLM: răspunsul primit are un format "
                "invalid. Detalii: %s",
                error
            )

            return self._create_error_response(
                "Serviciul AI a întors un răspuns invalid. "
                "Te rog să încerci din nou."
            )