import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


# Default title for a new conversation,
# before the first message is received.
DEFAULT_CONVERSATION_TITLE = "Conversație nouă"

# File that stores the active conversation's ID.
ACTIVE_SESSION_FILENAME = "active_session.json"


class SessionManager:
    """
    Saves and loads a single conversation.

    Each conversation has its own file, created automatically at:
    sessions/session_<id>.json
    """

    def __init__(
        self,
        session_id=None
    ):
        self.sessions_directory = (
            Path(__file__).parent
            / "sessions"
        )

        self.sessions_directory.mkdir(
            parents=True,
            exist_ok=True
        )

        if (
            not isinstance(session_id, str)
            or not session_id.strip()
        ):
            session_id = self.generate_session_id()

        self.session_id = session_id.strip()

        self.session_path = (
            self.sessions_directory
            / f"session_{self.session_id}.json"
        )

        # Populated by load_session() / save_session().
        self.title = DEFAULT_CONVERSATION_TITLE
        self.created_at = None

    @staticmethod
    def generate_session_id():
        """
        Generates a safe, unique ID
        for a new conversation.
        """

        return str(
            uuid.uuid4()
        )

    @classmethod
    def sessions_directory_path(cls):
        """
        Returns the folder where all
        conversations are saved.
        """

        directory = (
            Path(__file__).parent
            / "sessions"
        )

        directory.mkdir(
            parents=True,
            exist_ok=True
        )

        return directory

    @classmethod
    def list_sessions(cls):
        """
        Returns the metadata of all saved conversations
        (id, title, creation date, last modified date,
        message count), sorted descending by
        last modified date.
        """

        directory = cls.sessions_directory_path()

        sessions = []

        for file_path in directory.glob("session_*.json"):
            try:
                session_data = json.loads(
                    file_path.read_text(
                        encoding="utf-8"
                    )
                )

            except (
                OSError,
                json.JSONDecodeError
            ):
                continue

            if not isinstance(session_data, dict):
                continue

            session_id = session_data.get(
                "session_id"
            ) or file_path.stem[
                len("session_"):
            ]

            title = (
                session_data.get("title")
                or DEFAULT_CONVERSATION_TITLE
            )

            updated_at = session_data.get(
                "updated_at",
                ""
            )

            created_at = session_data.get(
                "created_at",
                updated_at
            )

            chat_history = session_data.get(
                "chat_history",
                []
            )

            if not isinstance(chat_history, list):
                chat_history = []

            message_count = sum(
                1
                for message in chat_history
                if (
                    isinstance(message, dict)
                    and message.get("role") == "user"
                )
            )

            sessions.append({
                "session_id": session_id,
                "title": title,
                "created_at": created_at,
                "updated_at": updated_at,
                "message_count": message_count
            })

        sessions.sort(
            key=lambda session: session["updated_at"],
            reverse=True
        )

        return sessions

    @classmethod
    def delete_session(cls, session_id):
        """
        Deletes a conversation's file from disk.

        Returns True if the file was deleted,
        False if it did not exist or could not
        be deleted.
        """

        if (
            not isinstance(session_id, str)
            or not session_id.strip()
        ):
            return False

        session_path = (
            cls.sessions_directory_path()
            / f"session_{session_id.strip()}.json"
        )

        if not session_path.exists():
            return False

        try:
            session_path.unlink()

            return True

        except OSError as error:
            logger.error(
                "Eroare la ștergerea conversației: %s: %s",
                type(error).__name__,
                error
            )

            return False

    @classmethod
    def get_active_session_id(cls):
        """
        Reads the active conversation's ID from
        sessions/active_session.json.
        """

        active_path = (
            cls.sessions_directory_path()
            / ACTIVE_SESSION_FILENAME
        )

        if not active_path.exists():
            return None

        try:
            active_data = json.loads(
                active_path.read_text(
                    encoding="utf-8"
                )
            )

        except (
            OSError,
            json.JSONDecodeError
        ):
            return None

        if not isinstance(active_data, dict):
            return None

        session_id = active_data.get(
            "active_session_id"
        )

        if (
            not isinstance(session_id, str)
            or not session_id.strip()
        ):
            return None

        return session_id.strip()

    @classmethod
    def set_active_session_id(cls, session_id):
        """
        Saves the active conversation's ID to
        sessions/active_session.json.
        """

        active_path = (
            cls.sessions_directory_path()
            / ACTIVE_SESSION_FILENAME
        )

        try:
            active_path.write_text(
                json.dumps(
                    {
                        "active_session_id": session_id
                    },
                    ensure_ascii=False,
                    indent=2
                ),
                encoding="utf-8"
            )

            return True

        except OSError as error:
            logger.error(
                "Eroare la salvarea conversației active: %s: %s",
                type(error).__name__,
                error
            )

            return False

    def _clean_chat_history(
        self,
        chat_history
    ):
        """
        Keeps only the messages shown in the interface:
        user and assistant.
        """

        if not isinstance(chat_history, list):
            return []

        clean_history = []

        for message in chat_history:
            if not isinstance(message, dict):
                continue

            role = message.get(
                "role"
            )

            content = message.get(
                "content",
                ""
            )

            if role not in {
                "user",
                "assistant"
            }:
                continue

            if not isinstance(content, str):
                content = str(
                    content
                )

            content = content.strip()

            if not content:
                continue

            clean_history.append({
                "role": role,
                "content": content
            })

        return clean_history

    def _clean_context_messages(
        self,
        messages
    ):
        """
        Keeps the messages used by the model,
        including tool_calls and tool results.
        """

        if not isinstance(messages, list):
            return []

        allowed_roles = {
            "system",
            "user",
            "assistant",
            "tool"
        }

        clean_messages = []

        for message in messages:
            if not isinstance(message, dict):
                continue

            if (
                message.get("role")
                not in allowed_roles
            ):
                continue

            clean_message = (
                message.copy()
            )

            content = clean_message.get(
                "content",
                ""
            )

            if content is None:
                clean_message["content"] = ""

            elif not isinstance(
                content,
                str
            ):
                clean_message["content"] = str(
                    content
                )

            clean_messages.append(
                clean_message
            )

        return clean_messages

    def _safe_integer(
        self,
        value
    ):
        """
        Converts a value into a non-negative integer.
        """

        try:
            return max(
                0,
                int(value)
            )

        except (
            TypeError,
            ValueError
        ):
            return 0

    def _safe_float(
        self,
        value
    ):
        """
        Converts a value into a non-negative float.
        """

        try:
            return max(
                0.0,
                float(value)
            )

        except (
            TypeError,
            ValueError
        ):
            return 0.0

    def save_session(
        self,
        conversation_context,
        chat_history,
        title=None
    ):
        """
        Saves the conversation and its metrics
        into a JSON file.
        """

        # Keep the original creation date if
        # the file already exists.
        created_at = self.created_at

        if not created_at and self.session_path.exists():
            try:
                existing_data = json.loads(
                    self.session_path.read_text(
                        encoding="utf-8"
                    )
                )

                if isinstance(existing_data, dict):
                    created_at = existing_data.get(
                        "created_at"
                    )

            except (
                OSError,
                json.JSONDecodeError
            ):
                created_at = None

        if not created_at:
            created_at = datetime.now(
                timezone.utc
            ).isoformat()

        self.created_at = created_at

        if title is None:
            title = self.title or DEFAULT_CONVERSATION_TITLE

        self.title = title

        context_messages = getattr(
            conversation_context,
            "messages",
            []
        )

        # The first message is not saved.
        #
        # It is the main system prompt, which is
        # rebuilt automatically on every startup.
        if (
            isinstance(context_messages, list)
            and context_messages
        ):
            saved_context_messages = (
                context_messages[1:]
            )

        else:
            saved_context_messages = []

        session_data = {
            "version": 1,

            "session_id": (
                self.session_id
            ),

            "title": (
                self.title
            ),

            "created_at": (
                self.created_at
            ),

            "updated_at": (
                datetime.now(
                    timezone.utc
                ).isoformat()
            ),

            "context_messages": (
                self._clean_context_messages(
                    saved_context_messages
                )
            ),

            "chat_history": (
                self._clean_chat_history(
                    chat_history
                )
            ),

            "metrics": {
                "input_tokens": (
                    self._safe_integer(
                        getattr(
                            conversation_context,
                            "input_tokens",
                            0
                        )
                    )
                ),

                "output_tokens": (
                    self._safe_integer(
                        getattr(
                            conversation_context,
                            "output_tokens",
                            0
                        )
                    )
                ),

                "compression_count": (
                    self._safe_integer(
                        getattr(
                            conversation_context,
                            "compression_count",
                            0
                        )
                    )
                ),

                "last_response_time": (
                    self._safe_float(
                        getattr(
                            conversation_context,
                            "last_response_time",
                            0.0
                        )
                    )
                ),

                "total_response_time": (
                    self._safe_float(
                        getattr(
                            conversation_context,
                            "total_response_time",
                            0.0
                        )
                    )
                ),

                "response_count": (
                    self._safe_integer(
                        getattr(
                            conversation_context,
                            "response_count",
                            0
                        )
                    )
                )
            }
        }

        # Write to a temporary file first.
        # This avoids leaving an incomplete JSON file
        # if the application stops mid-save.
        temporary_path = (
            self.session_path.with_suffix(
                ".tmp"
            )
        )

        try:
            temporary_path.write_text(
                json.dumps(
                    session_data,
                    ensure_ascii=False,
                    indent=2,
                    default=str
                ),
                encoding="utf-8"
            )

            temporary_path.replace(
                self.session_path
            )

            logger.info(
                "Sesiune salvată: %s",
                self.session_path
            )

            return True

        except (
            OSError,
            TypeError,
            ValueError
        ) as error:
            logger.error(
                "Eroare la salvarea sesiunii: %s: %s",
                type(error).__name__,
                error
            )

            return False

    def load_session(
        self,
        conversation_context
    ):
        """
        Loads the session into ConversationContext.

        Returns the history that must be
        displayed in the web interface.
        """

        if not self.session_path.exists():
            logger.info(
                "Nu există încă o sesiune salvată."
            )

            return []

        try:
            session_data = json.loads(
                self.session_path.read_text(
                    encoding="utf-8"
                )
            )

        except (
            OSError,
            json.JSONDecodeError
        ) as error:
            logger.error(
                "Eroare la încărcarea sesiunii: %s: %s",
                type(error).__name__,
                error
            )

            return []

        if not isinstance(
            session_data,
            dict
        ):
            logger.error(
                "Fișierul sesiunii are "
                "un format invalid."
            )

            return []

        self.title = (
            session_data.get("title")
            or DEFAULT_CONVERSATION_TITLE
        )

        self.created_at = session_data.get(
            "created_at"
        )

        saved_messages = (
            self._clean_context_messages(
                session_data.get(
                    "context_messages",
                    []
                )
            )
        )

        current_messages = getattr(
            conversation_context,
            "messages",
            []
        )

        if (
            not isinstance(current_messages, list)
            or not current_messages
        ):
            logger.error(
                "System Prompt-ul principal lipsește."
            )

            return []

        # Keep the freshly rebuilt system prompt.
        # The saved conversation is appended after it.
        conversation_context.messages = [
            current_messages[0],
            *saved_messages
        ]

        metrics = session_data.get(
            "metrics",
            {}
        )

        if not isinstance(metrics, dict):
            metrics = {}

        conversation_context.input_tokens = (
            self._safe_integer(
                metrics.get(
                    "input_tokens",
                    0
                )
            )
        )

        conversation_context.output_tokens = (
            self._safe_integer(
                metrics.get(
                    "output_tokens",
                    0
                )
            )
        )

        conversation_context.compression_count = (
            self._safe_integer(
                metrics.get(
                    "compression_count",
                    0
                )
            )
        )

        conversation_context.last_response_time = (
            self._safe_float(
                metrics.get(
                    "last_response_time",
                    0.0
                )
            )
        )

        conversation_context.total_response_time = (
            self._safe_float(
                metrics.get(
                    "total_response_time",
                    0.0
                )
            )
        )

        conversation_context.response_count = (
            self._safe_integer(
                metrics.get(
                    "response_count",
                    0
                )
            )
        )

        chat_history = (
            self._clean_chat_history(
                session_data.get(
                    "chat_history",
                    []
                )
            )
        )

        logger.info(
            "Sesiune încărcată: %s | "
            "mesaje de context restaurate: %d | "
            "mesaje vizibile restaurate: %d",
            self.session_path,
            len(saved_messages),
            len(chat_history)
        )

        return chat_history

    def get_session_path(
        self
    ):
        """
        Returns the path to the JSON file.
        """

        return self.session_path