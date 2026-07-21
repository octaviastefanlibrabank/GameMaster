import json
import logging
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from string import Template
from urllib.parse import parse_qs, urlsplit

from agent import Agent
from conversation_context import (
    ConversationContext,
    DEFAULT_MAX_CONTEXT_TOKENS
)
from embeddings_client import EmbeddingsClient
from llm_client import LLMClient
from logging_config import setup_logging
from session_manager import (
    DEFAULT_CONVERSATION_TITLE,
    SessionManager
)
from tools.tools import tools

setup_logging()
logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# APPLICATION COMPONENTS
# ---------------------------------------------------------

llm_client = LLMClient()

embeddings_client = EmbeddingsClient()


# ---------------------------------------------------------
# MULTIPLE CONVERSATIONS PER USER
# ---------------------------------------------------------
#
# A single user can have multiple separate conversations,
# each with its own session_id, history, internal context,
# tokens and cost.
#
# At any given time, a single conversation is "active" in
# memory (conversation_context, chat_history, agent).
# Switching conversations first saves the current one,
# then loads the requested one.

def migrate_legacy_session_if_needed():
    """
    Migrates the old sessions/current_session.json file
    (single-conversation format) to the new multi-conversation
    format, without losing history already saved by the user.
    """

    legacy_path = (
        SessionManager.sessions_directory_path()
        / "current_session.json"
    )

    if not legacy_path.exists():
        return None

    try:
        legacy_data = json.loads(
            legacy_path.read_text(
                encoding="utf-8"
            )
        )

    except (
        OSError,
        json.JSONDecodeError
    ):
        return None

    if not isinstance(legacy_data, dict):
        return None

    new_id = SessionManager.generate_session_id()

    title = DEFAULT_CONVERSATION_TITLE

    for message in legacy_data.get("chat_history", []):
        if (
            isinstance(message, dict)
            and message.get("role") == "user"
        ):
            title = build_conversation_title(
                message.get("content", "")
            )
            break

    legacy_data["session_id"] = new_id
    legacy_data["title"] = title
    legacy_data.setdefault(
        "created_at",
        legacy_data.get("updated_at")
    )

    new_manager = SessionManager(new_id)

    new_manager.session_path.write_text(
        json.dumps(
            legacy_data,
            ensure_ascii=False,
            indent=2,
            default=str
        ),
        encoding="utf-8"
    )

    # Keep the old file as a backup, outside the
    # normal conversation loading flow.
    legacy_path.rename(
        legacy_path.with_suffix(".json.bak")
    )

    logger.info(
        "Conversația veche a fost migrată: %s",
        new_manager.session_path
    )

    return new_id


def resolve_startup_session_id():
    """
    Determines which conversation should be opened
    when the server starts:

    1. the previous active conversation, if it still exists;
    2. the conversation migrated from the old format, if any;
    3. the most recently saved conversation, if another exists;
    4. a new conversation, otherwise.
    """

    active_id = SessionManager.get_active_session_id()

    if active_id:
        active_path = (
            SessionManager.sessions_directory_path()
            / f"session_{active_id}.json"
        )

        if active_path.exists():
            return active_id

    migrated_id = migrate_legacy_session_if_needed()

    if migrated_id:
        return migrated_id

    existing_sessions = SessionManager.list_sessions()

    if existing_sessions:
        return existing_sessions[0]["session_id"]

    return SessionManager.generate_session_id()


def build_conversation_title(message):
    """
    Automatically generates a short title from the first
    words of the user's message, without an extra call
    to the model.

    The title is truncated to roughly 40 characters max.
    """

    if not isinstance(message, str):
        return DEFAULT_CONVERSATION_TITLE

    # Collapse repeated whitespace / newlines.
    normalized = " ".join(
        message.split()
    )

    if not normalized:
        return DEFAULT_CONVERSATION_TITLE

    max_length = 40

    if len(normalized) <= max_length:
        return normalized

    truncated = normalized[:max_length]

    # Avoid cutting a word in the middle.
    last_space = truncated.rfind(" ")

    if last_space > 0:
        truncated = truncated[:last_space]

    return f"{truncated.rstrip()}…"


# session_manager, conversation_context, chat_history,
# conversation_title, active_session_id and agent together
# describe the current active conversation. They are
# reassigned by create_new_conversation() and
# switch_conversation().

active_session_id = resolve_startup_session_id()

session_manager = SessionManager(
    active_session_id
)

conversation_context = ConversationContext()

logger.debug(
    "Tokeni System Prompt: %d",
    conversation_context.system_prompt_tokens
)

# Load the previously saved conversation.
#
# If the file does not exist yet,
# chat_history will be an empty list.
chat_history = session_manager.load_session(
    conversation_context
)

conversation_title = session_manager.title

SessionManager.set_active_session_id(
    active_session_id
)


# ---------------------------------------------------------
# AGENT CREATION
# ---------------------------------------------------------

# The agent receives the context after the saved
# session has been loaded.
agent = Agent(
    llm_client=llm_client,
    context=conversation_context,
    tools=tools,
    embeddings_client=embeddings_client
)


def save_current_session():
    """
    Automatically saves:

    - the history visible in the interface;
    - the conversation title;
    - the context used by the model;
    - the tool results;
    - the input and output tokens;
    - the number of compressions.
    """

    return session_manager.save_session(
        conversation_context,
        chat_history,
        title=conversation_title
    )


# If we started with a brand-new conversation
# (no saved file yet), write it to disk right
# away so it shows up in the sidebar.
if not session_manager.session_path.exists():
    save_current_session()


def create_new_conversation():
    """
    Creates a new conversation and makes it active.

    - saves the current conversation first;
    - generates a unique ID (uuid4);
    - creates a new ConversationContext and Agent;
    - the visible history starts empty;
    - tokens and cost start at zero;
    - the initial title is "Conversație nouă".
    """

    global active_session_id
    global session_manager
    global conversation_context
    global chat_history
    global conversation_title
    global agent

    save_current_session()

    new_id = SessionManager.generate_session_id()

    session_manager = SessionManager(new_id)
    conversation_context = ConversationContext()
    chat_history = []
    conversation_title = DEFAULT_CONVERSATION_TITLE
    active_session_id = new_id

    agent = Agent(
        llm_client=llm_client,
        context=conversation_context,
        tools=tools,
        embeddings_client=embeddings_client
    )

    SessionManager.set_active_session_id(
        active_session_id
    )

    # Immediately write the empty conversation to disk,
    # so it shows up in the sidebar.
    save_current_session()


def build_export_data():
    """
    Builds the exportable data of the active conversation:
    title, export date and visible history.
    """

    return {
        "title": (
            conversation_title
            or DEFAULT_CONVERSATION_TITLE
        ),

        "exported_at": (
            datetime.now(
                timezone.utc
            ).isoformat()
        ),

        "chat_history": chat_history
    }


def import_conversation_from_json(raw_json):
    """
    Creates a new conversation from a previously exported
    history (JSON with a list of user/assistant messages).

    Accepts either the exact format produced by
    build_export_data(), or a plain list of messages.

    Returns True if the import succeeded.
    """

    global conversation_title

    try:
        data = json.loads(
            raw_json
        )

    except json.JSONDecodeError as error:
        logger.error(
            "Eroare import: JSON invalid: %s",
            error
        )
        return False

    if isinstance(data, dict):
        raw_history = data.get(
            "chat_history",
            []
        )

    elif isinstance(data, list):
        raw_history = data

    else:
        logger.error(
            "Eroare import: formatul JSON "
            "nu este recunoscut."
        )
        return False

    if not isinstance(raw_history, list):
        logger.error(
            "Eroare import: chat_history "
            "nu este o listă."
        )
        return False

    imported_history = []

    for message in raw_history:
        if not isinstance(message, dict):
            continue

        role = message.get("role")
        content = message.get("content", "")

        if role not in {"user", "assistant"}:
            continue

        if not isinstance(content, str):
            content = str(content)

        content = content.strip()

        if not content:
            continue

        imported_history.append({
            "role": role,
            "content": content
        })

    if not imported_history:
        logger.error(
            "Eroare import: nu au fost găsite "
            "mesaje valide în fișier."
        )
        return False

    # The imported conversation becomes a new, separate
    # conversation, so it does not mix with the current one.
    create_new_conversation()

    chat_history.extend(
        imported_history
    )

    imported_title = (
        data.get("title")
        if isinstance(data, dict)
        else None
    )

    if (
        isinstance(imported_title, str)
        and imported_title.strip()
    ):
        conversation_title = imported_title.strip()

    else:
        conversation_title = build_conversation_title(
            imported_history[0]["content"]
        )

    save_current_session()

    logger.info(
        "Conversație importată cu succes: %d mesaje",
        len(imported_history)
    )

    return True


def switch_conversation(target_session_id):
    """
    Switches to an existing conversation.

    - saves the current conversation first;
    - loads the history and context of the requested one;
    - recreates the Agent with the new context;
    - does not merge messages between conversations.
    """

    global active_session_id
    global session_manager
    global conversation_context
    global chat_history
    global conversation_title
    global agent

    if (
        not isinstance(target_session_id, str)
        or not target_session_id.strip()
    ):
        return

    target_session_id = target_session_id.strip()

    if target_session_id == active_session_id:
        return

    target_path = (
        SessionManager.sessions_directory_path()
        / f"session_{target_session_id}.json"
    )

    if not target_path.exists():
        logger.warning(
            "Conversația cerută nu există: %s",
            target_session_id
        )
        return

    save_current_session()

    new_manager = SessionManager(target_session_id)
    new_context = ConversationContext()
    new_chat_history = new_manager.load_session(
        new_context
    )

    session_manager = new_manager
    conversation_context = new_context
    chat_history = new_chat_history
    conversation_title = new_manager.title
    active_session_id = target_session_id

    agent = Agent(
        llm_client=llm_client,
        context=conversation_context,
        tools=tools,
        embeddings_client=embeddings_client
    )

    SessionManager.set_active_session_id(
        active_session_id
    )


def delete_conversation(target_session_id):
    """
    Deletes an existing conversation.

    - if the deleted conversation is the active one,
      switches to the most recently updated remaining
      conversation, or starts a brand-new one if none
      are left;
    - does not resave the deleted conversation's file
      (unlike switch_conversation(), which saves the
      current conversation before switching).
    """

    global active_session_id
    global session_manager
    global conversation_context
    global chat_history
    global conversation_title
    global agent

    if (
        not isinstance(target_session_id, str)
        or not target_session_id.strip()
    ):
        return

    target_session_id = target_session_id.strip()

    deleted = SessionManager.delete_session(
        target_session_id
    )

    if not deleted:
        logger.warning(
            "Conversația cerută pentru ștergere "
            "nu există: %s",
            target_session_id
        )
        return

    logger.info(
        "Conversație ștearsă: %s",
        target_session_id
    )

    if target_session_id != active_session_id:
        return

    remaining_sessions = SessionManager.list_sessions()

    if remaining_sessions:
        new_id = remaining_sessions[0]["session_id"]

        new_manager = SessionManager(new_id)
        new_context = ConversationContext()
        new_chat_history = new_manager.load_session(
            new_context
        )

        session_manager = new_manager
        conversation_context = new_context
        chat_history = new_chat_history
        conversation_title = new_manager.title
        active_session_id = new_id

    else:
        new_id = SessionManager.generate_session_id()

        session_manager = SessionManager(new_id)
        conversation_context = ConversationContext()
        chat_history = []
        conversation_title = DEFAULT_CONVERSATION_TITLE
        active_session_id = new_id

    agent = Agent(
        llm_client=llm_client,
        context=conversation_context,
        tools=tools,
        embeddings_client=embeddings_client
    )

    SessionManager.set_active_session_id(
        active_session_id
    )

    if not remaining_sessions:
        # Immediately write the new empty conversation
        # to disk, so it shows up in the sidebar.
        save_current_session()


# ---------------------------------------------------------
# CONVERSATION SIDEBAR
# ---------------------------------------------------------

def render_sidebar():
    """
    Builds the HTML for the list of saved conversations,
    highlighting the active conversation.
    """

    sessions = SessionManager.list_sessions()

    if not sessions:
        return (
            '<p class="sidebar-empty">'
            "Nu există încă alte conversații."
            "</p>"
        )

    items_html = []

    for session in sessions:
        session_id = session.get(
            "session_id",
            ""
        )

        title = (
            session.get("title")
            or DEFAULT_CONVERSATION_TITLE
        )

        message_count = session.get(
            "message_count",
            0
        )

        item_class = "conversation-item"

        if session_id == active_session_id:
            item_class += " active"

        items_html.append(
            f"""
            <div class="conversation-item-row">
                <form
                    method="POST"
                    action="/switch"
                    class="conversation-item-form"
                >
                    <input
                        type="hidden"
                        name="session_id"
                        value="{escape(session_id)}"
                    >

                    <button
                        type="submit"
                        class="{item_class}"
                    >
                        <span class="conversation-item-title">
                            {escape(title)}
                        </span>

                        <span class="conversation-item-meta">
                            {message_count} mesaje
                        </span>
                    </button>
                </form>

                <form
                    method="POST"
                    action="/delete"
                    class="conversation-delete-form"
                    onsubmit="return confirm('Ștergi această conversație? Acțiunea nu poate fi anulată.');"
                >
                    <input
                        type="hidden"
                        name="session_id"
                        value="{escape(session_id)}"
                    >

                    <button
                        type="submit"
                        class="conversation-delete-button"
                        title="Șterge conversația"
                        aria-label="Șterge conversația"
                    >
                        &times;
                    </button>
                </form>
            </div>
            """
        )

    return "\n".join(
        items_html
    )


# ---------------------------------------------------------
# CHAT HISTORY VISIBLE IN THE INTERFACE
# ---------------------------------------------------------

def render_chat_history():
    """
    Converts the conversation history into HTML.

    Only shows the user's messages and the Game
    Master's final responses.
    """

    if not chat_history:
        return """
        <div class="empty-state">
            <div class="empty-icon">🎲</div>

            <h2>Începe conversația</h2>

            <p>
                Poți începe o aventură, poți întreba despre
                un joc real sau poți cere explicarea unui termen.
            </p>
        </div>
        """

    rendered_messages = []

    for message in chat_history:
        if not isinstance(message, dict):
            continue

        role = message.get(
            "role",
            ""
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

        # Protect the content against
        # HTML injection.
        safe_content = escape(
            content
        )

        if role == "user":
            message_class = "user-message"
            bubble_class = "user-bubble"
            label = "Tu"
            avatar = "TU"

        else:
            message_class = "assistant-message"
            bubble_class = "assistant-bubble"
            label = "Game Master"
            avatar = "GM"

        rendered_messages.append(
            f"""
            <article class="message-row {message_class}">
                <div class="avatar">
                    {avatar}
                </div>

                <div class="message-content">
                    <div class="message-label">
                        {label}
                    </div>

                    <div class="message-bubble {bubble_class}">{safe_content}</div>
                </div>
            </article>
            """
        )

    return "\n".join(
        rendered_messages
    )


# ---------------------------------------------------------
# WEB PAGE TEMPLATE
# ---------------------------------------------------------

PAGE_TEMPLATE = Template(
    """
    <!DOCTYPE html>

    <html lang="ro">
    <head>
        <meta charset="UTF-8">

        <meta
            name="viewport"
            content="width=device-width, initial-scale=1.0"
        >

        <title>AI Game Master</title>

        <style>
            * {
                box-sizing: border-box;
            }

            :root {
                --background: #f1ebdf;
                --surface: #fffdf8;
                --surface-secondary: #f7f0e2;
                --text: #2b241d;
                --muted: #8a7c68;
                --border: #e5d8bf;
                --primary: #8a3324;
                --primary-dark: #6c2519;
                --primary-light: #f4e2d2;
                --accent: #ad7f34;
                --accent-light: #f1e2c2;
                --assistant-bubble: #efe7d6;
                --success: #4d7a4f;
                --ink: #26201a;
            }

            body {
                margin: 0;
                min-height: 100vh;

                background:
                    radial-gradient(
                        circle at top left,
                        rgba(173, 127, 52, 0.16) 0,
                        transparent 36%
                    ),
                    radial-gradient(
                        circle at bottom right,
                        rgba(138, 51, 36, 0.10) 0,
                        transparent 38%
                    ),
                    var(--background);

                color: var(--text);

                font-family:
                    "Segoe UI",
                    ui-sans-serif,
                    -apple-system,
                    BlinkMacSystemFont,
                    sans-serif;
            }

            .page {
                width: min(100% - 28px, 980px);
                margin: 28px auto;
            }

            .app-header {
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 20px;

                padding: 22px 26px;

                border-radius: 14px 14px 0 0;
                border-bottom: 3px solid var(--accent);

                background:
                    linear-gradient(
                        135deg,
                        #241e18,
                        #3d2f22
                    );

                color: #f4ecdd;
            }

            .brand {
                display: flex;
                align-items: center;
                gap: 15px;
            }

            .brand-icon {
                display: grid;

                width: 48px;
                height: 48px;

                place-items: center;

                border: 1px solid rgba(
                    173,
                    127,
                    52,
                    0.55
                );

                border-radius: 10px;

                background: rgba(
                    173,
                    127,
                    52,
                    0.16
                );

                font-size: 23px;
            }

            .brand h1 {
                margin: 0;

                color: #f7efdf;

                font-family:
                    Georgia,
                    "Iowan Old Style",
                    "Palatino Linotype",
                    serif;

                font-size: 23px;
                font-weight: 700;
                letter-spacing: 0.2px;
            }

            .brand p {
                margin: 5px 0 0;

                color: rgba(
                    244,
                    236,
                    221,
                    0.68
                );

                font-size: 13px;
            }

            .header-menu {
                position: relative;
            }

            .menu-button {
                display: flex;
                align-items: center;
                gap: 8px;

                padding: 10px 16px;

                border:
                    1px solid
                    rgba(247, 239, 223, 0.35);

                border-radius: 9px;

                background: rgba(247, 239, 223, 0.08);
                color: #f4ecdd;

                font: inherit;
                font-size: 13px;
                font-weight: 600;

                cursor: pointer;

                transition: background 0.15s ease;
            }

            .menu-button:hover {
                background: rgba(247, 239, 223, 0.16);
            }

            .menu-dropdown {
                position: absolute;
                top: calc(100% + 8px);
                right: 0;
                z-index: 20;

                display: flex;
                flex-direction: column;

                width: 270px;
                gap: 10px;

                padding: 14px;

                border: 1px solid var(--border);
                border-radius: 10px;

                background: var(--surface);

                box-shadow:
                    0 16px 34px
                    rgba(60, 44, 26, 0.22);
            }

            .menu-dropdown[hidden] {
                display: none;
            }

            .menu-section-label {
                margin: 0;

                color: var(--muted);

                font-size: 11px;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.4px;
            }

            .app-shell {
                display: flex;
                align-items: stretch;

                overflow: hidden;

                border:
                    1px solid
                    var(--border);

                border-top: 0;

                border-radius:
                    0 0 14px 14px;

                box-shadow:
                    0 16px 34px
                    rgba(
                        60,
                        44,
                        26,
                        0.14
                    );
            }

            .sidebar {
                display: flex;
                flex-direction: column;

                flex: 0 0 250px;
                width: 250px;

                gap: 12px;

                padding: 16px;

                overflow-y: auto;

                border-right:
                    1px solid
                    var(--border);

                background:
                    var(--surface-secondary);
            }

            .new-conversation-form {
                margin: 0;
            }

            .new-conversation-button {
                width: 100%;
                min-width: 0;
            }

            .conversation-list {
                display: flex;
                flex-direction: column;

                gap: 6px;
            }

            .conversation-item-row {
                display: flex;
                align-items: stretch;

                gap: 6px;
            }

            .conversation-item-form {
                flex: 1 1 auto;

                min-width: 0;
                margin: 0;
            }

            .conversation-delete-form {
                flex: 0 0 auto;

                margin: 0;
            }

            .conversation-delete-button {
                display: grid;

                width: 30px;
                height: 100%;

                min-width: 30px;

                place-items: center;

                border: 1px solid var(--border);
                border-radius: 9px;

                background: var(--surface);
                color: var(--muted);

                font-size: 15px;
                font-weight: 700;
                line-height: 1;

                transition:
                    border-color 0.15s ease,
                    background 0.15s ease,
                    color 0.15s ease;
            }

            .conversation-delete-button:hover {
                border-color: var(--primary);
                background: var(--primary-light);
                color: var(--primary-dark);
            }

            .conversation-item {
                display: block;
                width: 100%;

                height: auto;
                min-width: 0;

                padding: 9px 12px;

                border:
                    1px solid
                    var(--border);

                border-radius: 9px;
                border-left: 3px solid transparent;

                background: var(--surface);
                color: var(--text);

                text-align: left;

                font-size: 13px;
                font-weight: 600;

                transition:
                    border-color 0.15s ease,
                    background 0.15s ease;
            }

            .conversation-item:hover {
                border-color: var(--border);
                border-left-color: var(--accent);
                background: var(--accent-light);
            }

            .conversation-item.active {
                border-color: var(--border);
                border-left-color: var(--primary);
                background: var(--primary-light);
                color: var(--primary-dark);
            }

            .conversation-item-title {
                display: block;

                overflow: hidden;

                white-space: nowrap;
                text-overflow: ellipsis;
            }

            .conversation-item-meta {
                display: block;

                margin-top: 3px;

                color: var(--muted);

                font-size: 11px;
                font-weight: 500;
            }

            .conversation-item.active .conversation-item-meta {
                color: var(--primary-dark);
                opacity: 0.75;
            }

            .sidebar-empty {
                margin: 0;

                color: var(--muted);

                font-size: 12px;
            }

            .import-form {
                display: flex;
                flex-direction: column;

                gap: 6px;
            }

            .import-textarea {
                width: 100%;
                min-height: 46px;

                padding: 8px 10px;

                border:
                    1px solid
                    var(--border);

                border-radius: 9px;

                background: var(--surface);
                color: var(--text);

                font: inherit;
                font-size: 12px;

                resize: vertical;
            }

            .main-panel {
                display: flex;
                flex-direction: column;

                flex: 1 1 auto;
                min-width: 0;

                background: var(--surface);
            }

            .conversation-heading {
                padding: 16px 20px 0;

                color: var(--ink);

                font-family:
                    Georgia,
                    "Iowan Old Style",
                    "Palatino Linotype",
                    serif;

                font-size: 16px;
                font-weight: 700;
            }

            .metrics {
                display: grid;

                grid-template-columns:
                    repeat(4, 1fr);

                gap: 12px;

                padding: 16px 20px;

                border-bottom:
                    1px solid
                    var(--border);

                background:
                    var(--surface-secondary);
            }

            .metric {
                padding: 12px 14px;

                border:
                    1px solid
                    var(--border);

                border-radius: 10px;

                background: var(--surface);
            }

            .metric-label {
                display: block;

                margin-bottom: 5px;

                color: var(--muted);

                font-size: 12px;
            }

            .metric-value {
                font-size: 16px;
                font-weight: 700;
            }

            .chat-area {
                height: min(58vh, 590px);
                min-height: 390px;

                overflow-y: auto;

                padding: 24px;

                scroll-behavior: smooth;
            }

            .chat-area::-webkit-scrollbar {
                width: 9px;
            }

            .chat-area::-webkit-scrollbar-thumb {
                border:
                    2px solid var(--surface);

                border-radius: 999px;

                background: #d8c9a8;
            }

            .message-row {
                display: flex;
                align-items: flex-start;

                gap: 11px;

                margin-bottom: 22px;
            }

            .user-message {
                flex-direction: row-reverse;
            }

            .avatar {
                display: grid;

                flex: 0 0 36px;

                width: 36px;
                height: 36px;

                place-items: center;

                border-radius: 9px;

                background:
                    var(--accent-light);

                color: var(--accent);

                font-size: 11px;
                font-weight: 800;
            }

            .user-message .avatar {
                background: var(--primary);
                color: white;
            }

            .message-content {
                display: flex;
                flex-direction: column;

                max-width:
                    min(78%, 720px);
            }

            .user-message .message-content {
                align-items: flex-end;
            }

            .message-label {
                margin: 0 4px 7px;

                color: var(--muted);

                font-size: 10.5px;
                font-weight: 700;
                letter-spacing: 0.6px;
                text-transform: uppercase;
            }

            .message-bubble {
                display: inline-block;

                width: fit-content;
                max-width: 100%;

                padding: 13px 17px;

                border-radius: 14px;

                text-align: left;
                white-space: pre-wrap;
                overflow-wrap: anywhere;

                font-size: 15px;
                letter-spacing: 0.1px;
                text-rendering: optimizeLegibility;
            }

            .user-bubble {
                border-bottom-right-radius: 5px;

                background: var(--primary);

                color: #fdf6ee;

                line-height: 1.6;
            }

            .user-message .message-label {
                text-align: right;
            }

            .user-message .message-bubble {
                margin-left: auto;
            }

            .assistant-bubble {
                border:
                    1px solid
                    var(--border);

                border-bottom-left-radius: 5px;

                background:
                    var(--assistant-bubble);

                color: var(--ink);

                font-family:
                    Georgia,
                    "Iowan Old Style",
                    "Palatino Linotype",
                    serif;

                font-size: 15.5px;
                line-height: 1.75;
            }

            .empty-state {
                display: flex;

                min-height: 340px;

                flex-direction: column;
                align-items: center;
                justify-content: center;

                padding: 35px;

                text-align: center;
            }

            .empty-icon {
                display: grid;

                width: 68px;
                height: 68px;

                margin-bottom: 16px;

                place-items: center;

                border-radius: 16px;

                background:
                    var(--accent-light);

                font-size: 32px;
            }

            .empty-state h2 {
                margin: 0 0 8px;

                color: var(--ink);

                font-family:
                    Georgia,
                    "Iowan Old Style",
                    "Palatino Linotype",
                    serif;

                font-size: 21px;
            }

            .empty-state p {
                max-width: 500px;

                margin: 0;

                color: var(--muted);

                line-height: 1.55;
            }

            .composer-section {
                padding: 18px 20px 20px;

                border-top:
                    1px solid
                    var(--border);

                background:
                    var(--surface-secondary);
            }

            .composer {
                display: flex;
                align-items: flex-end;

                gap: 10px;

                padding: 8px;

                border:
                    1px solid
                    var(--border);

                border-radius: 14px;

                background: var(--surface);

                transition:
                    border-color 0.2s ease,
                    box-shadow 0.2s ease;
            }

            .composer:focus-within {
                border-color:
                    var(--primary);

                box-shadow:
                    0 0 0 4px
                    rgba(
                        138,
                        51,
                        36,
                        0.11
                    );
            }

            textarea {
                width: 100%;

                min-height: 48px;
                max-height: 145px;

                resize: vertical;

                border: 0;
                outline: 0;

                padding: 11px 12px;

                background: transparent;
                color: var(--text);

                font: inherit;
                line-height: 1.45;
            }

            textarea::placeholder {
                color: #98a2b3;
            }

            button {
                flex: 0 0 auto;

                min-width: 106px;
                height: 44px;

                border: 0;
                border-radius: 10px;

                background: var(--primary);
                color: #fdf6ee;

                cursor: pointer;

                font-size: 14px;
                font-weight: 700;
                letter-spacing: 0.1px;

                transition:
                    background 0.2s ease,
                    transform 0.1s ease;
            }

            button:hover {
                background:
                    var(--primary-dark);
            }

            button:active {
                transform:
                    translateY(1px);
            }

            button:disabled {
                cursor: wait;
                opacity: 0.7;
            }

            .composer-help {
                display: flex;
                justify-content: space-between;

                gap: 15px;

                margin-top: 9px;
                padding: 0 4px;

                color: var(--muted);

                font-size: 11px;
            }

            .context-status {
                color: var(--success);
                font-weight: 600;
            }

            .session-status {
                color: var(--primary);
                font-weight: 600;
            }

            @media (max-width: 760px) {
                .page {
                    width:
                        min(
                            100% - 16px,
                            980px
                        );

                    margin: 8px auto;
                }

                .app-header {
                    align-items: flex-start;

                    padding: 19px;

                    border-radius:
                        12px 12px 0 0;
                }

                .brand h1 {
                    font-size: 20px;
                }

                .app-shell {
                    flex-direction: column;
                }

                .sidebar {
                    width: 100%;
                    flex: 0 0 auto;

                    max-height: 190px;

                    border-right: 0;

                    border-bottom:
                        1px solid
                        var(--border);
                }

                .metrics {
                    grid-template-columns:
                        repeat(2, 1fr);

                    padding: 12px;
                }

                .chat-area {
                    height: 58vh;
                    min-height: 350px;

                    padding: 17px 12px;
                }

                .message-content {
                    max-width: 84%;
                }

                .composer-section {
                    padding: 13px 12px;
                }

                .composer {
                    align-items: stretch;
                    flex-direction: column;
                }

                button {
                    width: 100%;
                }

                .composer-help {
                    display: block;
                    line-height: 1.5;
                }

                .session-status {
                    display: block;
                    margin-top: 3px;
                }
            }
        </style>
    </head>

    <body>
        <main class="page">
            <header class="app-header">
                <div class="brand">
                    <div class="brand-icon">
                        🎲
                    </div>

                    <div>
                        <h1>AI Game Master</h1>

                        <p>
                            Aventuri interactive și informații despre jocuri
                        </p>
                    </div>
                </div>

                <div class="header-menu">
                    <button
                        type="button"
                        id="menu-toggle"
                        class="menu-button"
                        aria-expanded="false"
                        aria-controls="actions-menu"
                    >
                        ☰ Meniu
                    </button>

                    <div
                        id="actions-menu"
                        class="menu-dropdown"
                        hidden
                    >
                        <form
                            method="GET"
                            action="/export"
                            class="new-conversation-form"
                        >
                            <button
                                type="submit"
                                class="new-conversation-button"
                            >
                                Exportă conversația
                            </button>
                        </form>

                        <p class="menu-section-label">
                            Import
                        </p>

                        <form
                            method="POST"
                            action="/import"
                            class="import-form"
                        >
                            <textarea
                                name="history_json"
                                class="import-textarea"
                                placeholder="Lipește aici JSON exportat pentru a importa o conversație"
                            ></textarea>

                            <button
                                type="submit"
                                class="new-conversation-button"
                            >
                                Importă conversație
                            </button>
                        </form>
                    </div>
                </div>
            </header>

            <div class="app-shell">
                <aside class="sidebar">
                    <form
                        method="POST"
                        action="/new"
                        class="new-conversation-form"
                    >
                        <button
                            type="submit"
                            class="new-conversation-button"
                        >
                            + Conversație nouă
                        </button>
                    </form>

                    <div class="conversation-list">
                        $conversations_html
                    </div>
                </aside>

            <section class="main-panel">
                <div class="conversation-heading">
                    $conversation_title
                </div>

                <div class="metrics">
                    <div class="metric">
                        <span class="metric-label">
                            Mesaje trimise
                        </span>

                        <span class="metric-value">
                            $message_count
                        </span>
                    </div>

                    <div class="metric">
                        <span class="metric-label">
                            Input tokens
                        </span>

                        <span class="metric-value">
                            $input_tokens
                        </span>
                    </div>

                    <div class="metric">
                        <span class="metric-label">
                            Output tokens
                        </span>

                        <span class="metric-value">
                            $output_tokens
                        </span>
                    </div>

                    <div class="metric">
                        <span class="metric-label">
                            Cost estimat
                        </span>

                        <span class="metric-value">
                            $total_cost
                        </span>
                    </div>

                    <div class="metric">
                        <span class="metric-label">
                            Timp răspuns
                        </span>

                        <span class="metric-value">
                            $last_response_time
                        </span>
                    </div>
                </div>

                <section
                    id="chat-area"
                    class="chat-area"
                    aria-live="polite"
                >
                    $messages_html
                </section>

                <section class="composer-section">
                    <form
                        id="message-form"
                        class="composer"
                        method="POST"
                        action="/"
                    >
                        <textarea
                            id="message-input"
                            name="message"
                            rows="2"
                            maxlength="4000"
                            placeholder="Scrie mesajul tău..."
                            aria-label="Mesaj pentru Game Master"
                            autofocus
                            required
                        ></textarea>

                        <button
                            id="send-button"
                            type="submit"
                        >
                            Trimite
                        </button>
                    </form>

                    <div class="composer-help">
                        <span>
                            Enter pentru trimitere ·
                            Shift + Enter pentru rând nou
                        </span>

                        <span>
                            <span class="session-status">
                                Sesiune salvată automat
                            </span>

                            ·

                            <span class="context-status">
                                Context:
                                $current_context_tokens
                                /
                                $context_limit
                            </span>
                        </span>
                    </div>
                </section>
            </section>
            </div>
        </main>

        <script>
            const chatArea = document.getElementById(
                "chat-area"
            );

            const form = document.getElementById(
                "message-form"
            );

            const input = document.getElementById(
                "message-input"
            );

            const sendButton = document.getElementById(
                "send-button"
            );

            function scrollChatToBottom() {
                chatArea.scrollTop =
                    chatArea.scrollHeight;
            }

            scrollChatToBottom();

            input.addEventListener(
                "keydown",
                function (event) {
                    if (
                        event.key === "Enter"
                        && !event.shiftKey
                    ) {
                        event.preventDefault();

                        if (
                            input.value.trim()
                        ) {
                            form.requestSubmit();
                        }
                    }
                }
            );

            form.addEventListener(
                "submit",
                function () {
                    sendButton.disabled = true;

                    sendButton.textContent =
                        "Se generează...";
                }
            );

            const menuToggle = document.getElementById(
                "menu-toggle"
            );

            const actionsMenu = document.getElementById(
                "actions-menu"
            );

            function closeActionsMenu() {
                actionsMenu.hidden = true;

                menuToggle.setAttribute(
                    "aria-expanded",
                    "false"
                );
            }

            function openActionsMenu() {
                actionsMenu.hidden = false;

                menuToggle.setAttribute(
                    "aria-expanded",
                    "true"
                );
            }

            menuToggle.addEventListener(
                "click",
                function (event) {
                    event.stopPropagation();

                    if (actionsMenu.hidden) {
                        openActionsMenu();
                    } else {
                        closeActionsMenu();
                    }
                }
            );

            document.addEventListener(
                "click",
                function (event) {
                    if (
                        !actionsMenu.hidden
                        && !actionsMenu.contains(event.target)
                        && event.target !== menuToggle
                    ) {
                        closeActionsMenu();
                    }
                }
            );

            document.addEventListener(
                "keydown",
                function (event) {
                    if (event.key === "Escape") {
                        closeActionsMenu();
                    }
                }
            );
        </script>
    </body>
    </html>
    """
)


# ---------------------------------------------------------
# CONSTRUIREA PAGINII
# ---------------------------------------------------------

def build_page():
    """
    Builds the complete page using:

    - the visible history;
    - the accumulated tokens;
    - the estimated cost;
    - the context size.
    """

    input_tokens = (
        conversation_context.input_tokens
    )

    output_tokens = (
        conversation_context.output_tokens
    )

    total_cost = (
        conversation_context
        .calculate_total_cost()
    )

    last_response_time = (
        conversation_context.last_response_time
    )

    try:
        current_context_tokens = (
            conversation_context
            .get_current_context_tokens()
        )

    except Exception as error:
        logger.error(
            "Eroare la calcularea contextului: %s: %s",
            type(error).__name__,
            error
        )

        current_context_tokens = 0

    message_count = sum(
        1
        for message in chat_history
        if (
            isinstance(message, dict)
            and message.get("role")
            == "user"
        )
    )

    return PAGE_TEMPLATE.substitute(
        conversations_html=render_sidebar(),
        conversation_title=escape(
            conversation_title
            or DEFAULT_CONVERSATION_TITLE
        ),
        messages_html=render_chat_history(),
        message_count=message_count,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_cost=f"{total_cost:.6f}",
        last_response_time=(
            f"{last_response_time:.2f}s"
            if last_response_time
            else "—"
        ),
        current_context_tokens=(
            current_context_tokens
        ),
        context_limit=(
            DEFAULT_MAX_CONTEXT_TOKENS
        )
    )


# ---------------------------------------------------------
# HTTP HANDLER
# ---------------------------------------------------------

class Handler(BaseHTTPRequestHandler):

    def send_html(
        self,
        html,
        status_code=200
    ):
        """
        Sends an HTML response to the browser.
        """

        encoded_html = html.encode(
            "utf-8"
        )

        self.send_response(
            status_code
        )

        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
        )

        self.send_header(
            "Content-Length",
            str(len(encoded_html))
        )

        # Prevents the browser from keeping
        # a stale version of the page.
        self.send_header(
            "Cache-Control",
            "no-store"
        )

        self.end_headers()

        self.wfile.write(
            encoded_html
        )

    def send_export(
        self
    ):
        """
        Sends the active conversation's history as a
        downloadable JSON file.
        """

        export_data = build_export_data()

        export_json = json.dumps(
            export_data,
            ensure_ascii=False,
            indent=2,
            default=str
        ).encode("utf-8")

        # Keep only alphanumeric characters in the
        # filename, to avoid an invalid or unsafe
        # value in the HTTP header.
        safe_title = "".join(
            character
            if character.isalnum()
            else "_"
            for character in (
                conversation_title
                or "conversatie"
            )
        ).strip("_") or "conversatie"

        filename = f"{safe_title}.json"

        self.send_response(200)

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )

        self.send_header(
            "Content-Disposition",
            f'attachment; filename="{filename}"'
        )

        self.send_header(
            "Content-Length",
            str(len(export_json))
        )

        self.end_headers()

        self.wfile.write(
            export_json
        )

    def redirect_to_home(
        self
    ):
        """
        Redirects the browser after a POST.

        This way, a page refresh does not
        resend the last message.
        """

        self.send_response(303)

        self.send_header(
            "Location",
            "/"
        )

        self.end_headers()

    def do_GET(
        self
    ):
        """
        Renders the main page
        and the full history.
        """

        # Ignore the query string (?...), since some
        # browsers add it automatically when submitting
        # a GET form with no fields filled in.
        request_path = urlsplit(
            self.path
        ).path

        if request_path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return

        if request_path == "/export":
            self.send_export()
            return

        if request_path != "/":
            self.send_html(
                "<h1>404 - Pagina nu există</h1>",
                status_code=404
            )
            return

        html = build_page()

        self.send_html(
            html
        )

    def read_form_data(
        self
    ):
        """
        Reads and decodes the data sent
        through a POST form.
        """

        try:
            content_length = int(
                self.headers.get(
                    "Content-Length",
                    0
                )
            )

        except ValueError:
            content_length = 0

        body = self.rfile.read(
            content_length
        ).decode(
            "utf-8",
            errors="replace"
        )

        return parse_qs(
            body
        )

    def do_POST(
        self
    ):
        """
        Routes POST requests:

        - /new: creates a new conversation;
        - /switch: switches to an existing conversation;
        - /delete: deletes an existing conversation;
        - /import: creates a new conversation from exported JSON;
        - /: sends the message to the agent and saves the session.
        """

        # Ignore the query string (?...), for the same
        # reason as in do_GET.
        request_path = urlsplit(
            self.path
        ).path

        if request_path == "/new":
            create_new_conversation()
            self.redirect_to_home()
            return

        if request_path == "/switch":
            form_data = self.read_form_data()

            target_session_id = form_data.get(
                "session_id",
                [""]
            )[0].strip()

            if target_session_id:
                switch_conversation(
                    target_session_id
                )

            self.redirect_to_home()
            return

        if request_path == "/delete":
            form_data = self.read_form_data()

            target_session_id = form_data.get(
                "session_id",
                [""]
            )[0].strip()

            if target_session_id:
                delete_conversation(
                    target_session_id
                )

            self.redirect_to_home()
            return

        if request_path == "/import":
            form_data = self.read_form_data()

            raw_json = form_data.get(
                "history_json",
                [""]
            )[0]

            if raw_json.strip():
                import_conversation_from_json(
                    raw_json
                )

            self.redirect_to_home()
            return

        if request_path != "/":
            self.send_html(
                "<h1>404 - Pagina nu există</h1>",
                status_code=404
            )
            return

        form_data = self.read_form_data()

        user_message = form_data.get(
            "message",
            [""]
        )[0].strip()

        if not user_message:
            self.redirect_to_home()
            return

        global conversation_title

        # Automatically generate the conversation title from
        # the user's first message, without an extra call
        # to the model.
        if not chat_history:
            conversation_title = build_conversation_title(
                user_message
            )

        chat_history.append({
            "role": "user",
            "content": user_message
        })

        try:
            # The agent:
            #
            # 1. checks the context limit;
            # 2. performs semantic search;
            # 3. calls the necessary tools;
            # 4. generates the response;
            # 5. updates tokens and cost.
            ai_response = agent.process_message(
                user_message
            )

        except Exception as error:
            logger.error(
                "Eroare în interfața web: %s: %s",
                type(error).__name__,
                error
            )

            ai_response = (
                "A apărut o eroare la procesarea "
                "mesajului, dar serverul a rămas pornit."
            )

        if not isinstance(
            ai_response,
            str
        ):
            ai_response = str(
                ai_response
            )

        chat_history.append({
            "role": "assistant",
            "content": ai_response
        })

        save_current_session()

        # Redirect after POST.
        #
        # This way, a page refresh does not
        # resend the last message.
        self.redirect_to_home()


# ---------------------------------------------------------
# SERVERUL HTTP
# ---------------------------------------------------------

class ReusableHTTPServer(HTTPServer):
    """
    Allows the server to restart quickly
    on the same port.
    """

    allow_reuse_address = True


def run_server():
    """
    Starts the web server.
    """

    server = ReusableHTTPServer(
        (
            "localhost",
            8000
        ),
        Handler
    )

    logger.info(
        "Server pornit la http://localhost:8000"
    )

    logger.info(
        "Fișier sesiune: %s",
        session_manager.get_session_path()
    )

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        logger.info(
            "Server oprit."
        )

    finally:
        # Save one more time before
        # the server shuts down.
        save_current_session()

        server.server_close()


if __name__ == "__main__":
    run_server()
