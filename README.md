# AI Game Master

An AI agent that acts as a Game Master: it holds a conversation with the user, uses tools (dice, coin flip, action resolution, a lucky number, Wikipedia lookup) and grounds its answers in a local knowledge base (facts, procedures, prompts) through semantic retrieval.

The project can be used either from the command line (`main.py`) or through a minimal web interface (`web_app.py`).

## Requirements

- Python 3.10 or newer
- The packages listed in `requirements.txt`
- Access to a chat service compatible with the OpenAI Chat Completions API (an Azure AI Foundry endpoint is configured by default, see `config.py`)
- A local [Ollama](https://ollama.com) server, used to generate the embeddings needed for retrieval

## Installation

1. Open a terminal in the `lab_5_skel` folder.

2. (Recommended) Create a virtual environment:

   ```
   python -m venv venv
   venv\Scripts\activate
   ```

3. Install the dependencies:

   ```
   pip install -r requirements.txt
   ```

4. Start Ollama and pull the model used for embeddings:

   ```
   ollama pull bge-m3
   ```

   Ollama must be running at `http://localhost:11434` (the default address), matching `EMBEDDINGS_ENDPOINT` in `config.py`.

5. Check `config.py`:

   - `MODEL_NAME`, `AZURE_ENDPOINT`, `API_KEY` must point to a valid chat service compatible with the OpenAI SDK.
   - `EMBEDDINGS_MODEL` / `EMBEDDINGS_ENDPOINT` must match the model served through Ollama.

   Note: `API_KEY` is currently written directly in `config.py`. For a project that ends up in a public repository, move it to an environment variable instead of keeping it in code.

## Building the knowledge base

On first run, the application needs the `embeddings.json` file, generated from the documents in `knowledge/facts` and `knowledge/procedures`:

```
python embedding_generator.py
```

If `embeddings.json` already exists, the command does not regenerate anything. If this step is skipped or fails, the application still starts and works, just without information from the knowledge base (retrieval falls back automatically).

## Running

### Command-line interface (colored)

```
python main.py
```

Type messages directly in the terminal; `exit` ends the conversation.

### Web interface

```
python web_app.py
```

Then open `http://localhost:8000` in a browser.

## Features

- **Conversation persistence** — every conversation is automatically saved to `sessions/session_<id>.json`.
- **Multiple conversations** — the web interface lets you create and switch between conversations, listed in a sidebar.
- **One history per person** — each logged-in email address has its own set of conversations; nobody sees or affects another user's history. Login is email-only, without a password.
- **Interactive menu** — a dropdown menu in the web header groups the export and import actions.
- **Export / import** — a conversation's history can be downloaded as JSON and re-imported later (web interface).
- **Tools available to the agent**: `dice_roll`, `coin_flip`, `resolve_action`, `lucky_number`, `game_guide_lookup` (Wikipedia search).
- **Semantic retrieval (RAG)** — chunking with configurable overlap, a minimum similarity threshold, and a token budget for the injected context.
- **Automatic context compression** — old history is automatically summarized once the conversation grows too long.
- **Performance metrics** — the latency of each response is measured and shown in the web interface's metrics bar.
- **Structured logging** — every application event is written both to the console and to `app.log` (`timestamp | level | module | message`).

## Project structure

```
main.py                    CLI entry point
web_app.py                  Web entry point (HTTP server, no external framework)
agent.py                    Conversation orchestration: tools, retrieval, model calls
llm_client.py                Communication with the chat model
embeddings_client.py         Embedding generation and semantic search
embedding_generator.py       Script that builds embeddings.json from the knowledge base
document_chunker.py          Splits the documents in knowledge/ into chunks
conversation_context.py      Conversation history, tokens, cost, latency, auto-compression
session_manager.py           Saving/loading conversations to and from disk
logging_config.py            Centralized logging configuration
config.py                    Configuration (model, endpoints, thresholds, prices)
utils.py                     Helper functions (token counting)
tools/                       Tools available to the agent
knowledge/                   Knowledge base (facts, procedures, prompts)
sessions/                    Saved conversations (created automatically)
```

## Logs

The `app.log` file is created automatically in the project folder and contains the application's event history (errors, info, debug messages), in parallel with what is shown in the console.
