import re

import requests

from tools.tool import Tool


WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"

REQUEST_TIMEOUT_SECONDS = 10

# Maximum length for the general game overview.
MAX_GAME_EXTRACT_LENGTH = 2200

# Maximum length for a term explanation.
MAX_TERM_PASSAGE_LENGTH = 1800

# Return at most 3 relevant sentences for a term.
MAX_TERM_SENTENCES = 3

USER_AGENT = (
    "AI-Game-Master/1.0 "
    "(educational student project)"
)

ALLOWED_REQUEST_TYPES = {
    "overview",
    "how_to_play",
    "beginner_strategy",
    "term_explanation"
}


def _send_wikipedia_request(
    parameters: dict
) -> dict:
    """
    Sends a request to the Wikipedia API
    and returns the JSON response.
    """

    response = requests.get(
        WIKIPEDIA_API_URL,
        params=parameters,
        headers={
            "User-Agent": USER_AGENT
        },
        timeout=REQUEST_TIMEOUT_SECONDS
    )

    response.raise_for_status()

    return response.json()


def _search_wikipedia_pages(
    search_query: str,
    result_limit: int = 5
) -> list:
    """
    Searches for pages on Wikipedia.
    """

    parameters = {
        "action": "query",
        "list": "search",
        "srsearch": search_query,
        "srnamespace": 0,
        "srlimit": result_limit,
        "srsort": "relevance",
        "format": "json",
        "formatversion": 2,
        "utf8": 1
    }

    data = _send_wikipedia_request(
        parameters
    )

    return (
        data
        .get("query", {})
        .get("search", [])
    )


def _get_page_information(
    page_title: str,
    intro_only: bool = True
) -> dict | None:
    """
    Gets the text and URL of a Wikipedia page.

    For general information, only the intro is read.
    For term explanations, the full article may be read.
    """

    parameters = {
        "action": "query",
        "prop": "extracts|info",
        "titles": page_title,
        "explaintext": 1,
        "redirects": 1,
        "inprop": "url",
        "format": "json",
        "formatversion": 2,
        "utf8": 1
    }

    if intro_only:
        parameters["exintro"] = 1

    data = _send_wikipedia_request(
        parameters
    )

    pages = (
        data
        .get("query", {})
        .get("pages", [])
    )

    if not pages:
        return None

    page = pages[0]

    if page.get("missing") is True:
        return None

    extract = (
        page
        .get("extract", "")
        .strip()
    )

    if not extract:
        return None

    return {
        "title": page.get(
            "title",
            page_title
        ),
        "extract": extract,
        "url": page.get("fullurl")
    }


def _normalize_text(
    text: str
) -> str:
    """
    Normalizes a text for comparisons.
    """

    if not isinstance(text, str):
        return ""

    return (
        text
        .strip()
        .casefold()
    )


def _build_exact_term_pattern(
    term: str
) -> re.Pattern | None:
    """
    Builds a regex for the whole term.

    Example:
    ARAM will be matched in "ARAM mode",
    but not in "Paramount".
    """

    if not isinstance(term, str):
        return None

    clean_term = term.strip()

    if not clean_term:
        return None

    return re.compile(
        rf"(?<!\w){re.escape(clean_term)}(?!\w)",
        re.IGNORECASE
    )


def _contains_exact_term(
    text: str,
    term: str
) -> bool:
    """
    Checks whether the text contains the whole term.
    """

    if not isinstance(text, str):
        return False

    pattern = _build_exact_term_pattern(
        term
    )

    if pattern is None:
        return False

    return bool(
        pattern.search(text)
    )


def _select_best_game_result(
    game_name: str,
    search_results: list
) -> dict | None:
    """
    Selects the page that best matches
    the game name.
    """

    valid_results = [
        result
        for result in search_results
        if isinstance(result, dict)
    ]

    if not valid_results:
        return None

    normalized_game_name = _normalize_text(
        game_name
    )

    for result in valid_results:
        title = (
            result
            .get("title", "")
            .strip()
        )

        normalized_title = _normalize_text(
            title
        )

        if (
            normalized_title == normalized_game_name
            or normalized_title.startswith(
                normalized_game_name + " ("
            )
        ):
            return result

    return valid_results[0]


def _order_term_results(
    search_results: list,
    term: str,
    game_name: str
) -> list:
    """
    Orders pages by relevance to the
    searched game and term.
    """

    normalized_term = _normalize_text(
        term
    )

    normalized_game_name = _normalize_text(
        game_name
    )

    def calculate_score(
        result: dict
    ) -> int:
        if not isinstance(result, dict):
            return 0

        title = (
            result
            .get("title", "")
            .strip()
        )

        normalized_title = _normalize_text(
            title
        )

        score = 0

        # Prefer the exact game page.
        if (
            normalized_game_name
            and normalized_title
            == normalized_game_name
        ):
            score += 100

        elif (
            normalized_game_name
            and normalized_title.startswith(
                normalized_game_name + " ("
            )
        ):
            score += 90

        # Then prefer pages dedicated to the term.
        if normalized_title == normalized_term:
            score += 80

        elif _contains_exact_term(
            title,
            term
        ):
            score += 60

        if (
            normalized_game_name
            and normalized_game_name
            in normalized_title
        ):
            score += 40

        return score

    return sorted(
        search_results,
        key=calculate_score,
        reverse=True
    )


def _split_into_sentences(
    text: str
) -> list:
    """
    Splits the text into sentences.
    """

    if not isinstance(text, str):
        return []

    # Collapse repeated whitespace and
    # newlines into a single space.
    clean_text = re.sub(
        r"\s+",
        " ",
        text
    ).strip()

    if not clean_text:
        return []

    # Split after a period, question mark
    # or exclamation mark.
    sentences = re.split(
        r"(?<=[.!?])\s+",
        clean_text
    )

    return [
        sentence.strip()
        for sentence in sentences
        if sentence.strip()
    ]


def _take_first_sentences(
    text: str,
    maximum_sentences: int = MAX_TERM_SENTENCES
) -> str | None:
    """
    Returns the first sentences of a text.
    """

    sentences = _split_into_sentences(
        text
    )

    if not sentences:
        return None

    passage = " ".join(
        sentences[:maximum_sentences]
    ).strip()

    if not passage:
        return None

    return passage[
        :MAX_TERM_PASSAGE_LENGTH
    ]


def _extract_sentence_window(
    paragraph: str,
    patterns: list
) -> str | None:
    """
    Extracts at most 3 sentences around the term.

    Keeps, when available:
    - the previous sentence;
    - the sentence containing the term;
    - the next sentence.
    """

    if not isinstance(paragraph, str):
        return None

    if not isinstance(patterns, list):
        return None

    valid_patterns = [
        pattern
        for pattern in patterns
        if hasattr(pattern, "search")
    ]

    if not valid_patterns:
        return None

    sentences = _split_into_sentences(
        paragraph
    )

    if not sentences:
        return None

    matching_index = None

    for index, sentence in enumerate(
        sentences
    ):
        term_found = any(
            pattern.search(sentence)
            for pattern in valid_patterns
        )

        if term_found:
            matching_index = index
            break

    if matching_index is None:
        return None

    # Start, when possible,
    # from the previous sentence.
    start_index = max(
        0,
        matching_index - 1
    )

    end_index = min(
        len(sentences),
        start_index + MAX_TERM_SENTENCES
    )

    # Make sure the sentence containing the
    # term is included in the result.
    if matching_index >= end_index:
        end_index = min(
            len(sentences),
            matching_index + 1
        )

        start_index = max(
            0,
            end_index - MAX_TERM_SENTENCES
        )

    selected_sentences = sentences[
        start_index:end_index
    ]

    passage = " ".join(
        selected_sentences
    ).strip()

    if not passage:
        return None

    return passage[
        :MAX_TERM_PASSAGE_LENGTH
    ]


def _extract_relevant_term_passage(
    source_text: str,
    term: str
) -> str | None:
    """
    Extracts only the sentences relevant to the term.

    Fixes two problems:

    - ARAM is no longer confused with Paramount;
    - Nether no longer returns a long paragraph
      about Minecraft's development history.
    """

    if not isinstance(source_text, str):
        return None

    if not isinstance(term, str):
        return None

    clean_term = term.strip()

    if not clean_term:
        return None

    paragraphs = [
        paragraph.strip()
        for paragraph in source_text.split("\n")
        if paragraph.strip()
    ]

    if not paragraphs:
        return None

    exact_term_pattern = (
        _build_exact_term_pattern(
            clean_term
        )
    )

    if exact_term_pattern is None:
        return None

    # 1. Look for the exact term.
    #
    # Use the first relevant paragraph, since the
    # first occurrence usually holds the main explanation.
    for paragraph in paragraphs:
        if not exact_term_pattern.search(
            paragraph
        ):
            continue

        passage = _extract_sentence_window(
            paragraph,
            [exact_term_pattern]
        )

        if passage:
            return passage

    # 2. Fallback for expressions such as:
    # "the Nether", "Summoner's Rift", etc.
    term_words = [
        word
        for word in re.findall(
            r"[A-Za-z0-9]+",
            clean_term
        )
        if len(word) >= 3
    ]

    if not term_words:
        return None

    word_patterns = []

    for word in term_words:
        pattern = _build_exact_term_pattern(
            word
        )

        if pattern is not None:
            word_patterns.append(
                pattern
            )

    if not word_patterns:
        return None

    scored_paragraphs = []

    for paragraph_index, paragraph in enumerate(
        paragraphs
    ):
        score = sum(
            1
            for pattern in word_patterns
            if pattern.search(paragraph)
        )

        if score > 0:
            scored_paragraphs.append(
                (
                    score,
                    paragraph_index,
                    paragraph
                )
            )

    if not scored_paragraphs:
        return None

    # Prefer:
    # 1. the paragraph with the most matching words;
    # 2. on a tie, the first paragraph in the article.
    scored_paragraphs.sort(
        key=lambda item: (
            -item[0],
            item[1]
        )
    )

    best_paragraph = (
        scored_paragraphs[0][2]
    )

    return _extract_sentence_window(
        best_paragraph,
        word_patterns
    )


def _lookup_game_information(
    game_name: str
) -> dict | None:
    """
    Looks up the main page of a real game.
    """

    search_results = _search_wikipedia_pages(
        f'"{game_name}" video game'
    )

    best_result = _select_best_game_result(
        game_name,
        search_results
    )

    if best_result is None:
        return None

    page_title = best_result.get(
        "title",
        game_name
    )

    return _get_page_information(
        page_title,
        intro_only=True
    )


def _lookup_game_term(
    term: str,
    game_name: str
) -> dict | None:
    """
    Looks up a term specific to a real game.
    """

    if game_name:
        search_query = (
            f'"{term}" "{game_name}"'
        )
    else:
        search_query = (
            f'"{term}" video game'
        )

    search_results = _search_wikipedia_pages(
        search_query,
        result_limit=8
    )

    # Also add the game's main page,
    # since the term may be explained there.
    if game_name:
        game_results = _search_wikipedia_pages(
            f'"{game_name}" video game',
            result_limit=3
        )

        existing_titles = {
            result.get("title")
            for result in search_results
            if isinstance(result, dict)
        }

        for game_result in game_results:
            if not isinstance(
                game_result,
                dict
            ):
                continue

            title = game_result.get(
                "title"
            )

            if title not in existing_titles:
                search_results.append(
                    game_result
                )

                existing_titles.add(
                    title
                )

    ordered_results = _order_term_results(
        search_results,
        term,
        game_name
    )

    # Check several pages until
    # the term is found in the text.
    for result in ordered_results[:6]:
        if not isinstance(result, dict):
            continue

        page_title = result.get(
            "title",
            ""
        )

        if not page_title:
            continue

        page_information = (
            _get_page_information(
                page_title,
                intro_only=False
            )
        )

        if page_information is None:
            continue

        relevant_passage = (
            _extract_relevant_term_passage(
                page_information["extract"],
                term
            )
        )

        # If the page title is the term itself,
        # use only the first 3 sentences,
        # not the whole article intro.
        term_in_title = _contains_exact_term(
            page_information["title"],
            term
        )

        if (
            relevant_passage is None
            and term_in_title
        ):
            relevant_passage = (
                _take_first_sentences(
                    page_information["extract"]
                )
            )

        if relevant_passage:
            return {
                "title": (
                    page_information["title"]
                ),
                "extract": relevant_passage,
                "url": (
                    page_information["url"]
                )
            }

    return None


def game_guide_lookup(
    request_type: str,
    game_name: str = "",
    term: str = ""
) -> dict:
    """
    Searches Wikipedia for information about:

    - a real video game;
    - how it is played;
    - general beginner advice;
    - a term specific to the game.
    """

    if not isinstance(request_type, str):
        return {
            "found": False,
            "error": (
                "Request type must be a string."
            )
        }

    clean_request_type = (
        request_type
        .strip()
        .casefold()
    )

    if (
        clean_request_type
        not in ALLOWED_REQUEST_TYPES
    ):
        return {
            "found": False,
            "error": (
                "Request type must be overview, "
                "how_to_play, beginner_strategy "
                "or term_explanation."
            )
        }

    if not isinstance(game_name, str):
        return {
            "found": False,
            "error": (
                "Game name must be a string."
            )
        }

    if not isinstance(term, str):
        return {
            "found": False,
            "error": (
                "Term must be a string."
            )
        }

    clean_game_name = game_name.strip()
    clean_term = term.strip()

    # For general information,
    # the game name is required.
    if (
        clean_request_type
        != "term_explanation"
        and not clean_game_name
    ):
        return {
            "found": False,
            "error": (
                "Game name cannot be empty."
            ),
            "fallback": (
                "Ask the user for the name "
                "of the real video game."
            )
        }

    # For a term explanation,
    # the term is required.
    if (
        clean_request_type
        == "term_explanation"
        and not clean_term
    ):
        return {
            "found": False,
            "error": (
                "The game term cannot be empty."
            ),
            "fallback": (
                "Ask the user which term "
                "must be explained."
            )
        }

    try:
        if (
            clean_request_type
            == "term_explanation"
        ):
            page_information = (
                _lookup_game_term(
                    clean_term,
                    clean_game_name
                )
            )

            if page_information is None:
                return {
                    "found": False,
                    "game_name": (
                        clean_game_name
                    ),
                    "term": clean_term,
                    "request_type": (
                        clean_request_type
                    ),
                    "error": (
                        "No relevant Wikipedia "
                        "explanation was found "
                        "for this game term."
                    ),
                    "fallback": (
                        "Tell the user that the "
                        "term could not be verified "
                        "using Wikipedia. Do not "
                        "invent an explanation."
                    )
                }

            answer_guidance = (
                "Answer in the user's language. "
                "Explain the term clearly in 2 to 4 "
                "short sentences. Start with what the "
                "term means or what it stands for, "
                "then explain how it is connected to "
                "the game. Use only the returned "
                "Wikipedia passage. Do not mention "
                "internal tool names or request types. "
                "Mention the Wikipedia source once "
                "at the end."
            )

            return {
                "found": True,
                "game_name": clean_game_name,
                "term": clean_term,
                "request_type": (
                    clean_request_type
                ),
                "source_title": (
                    page_information["title"]
                ),
                "source_url": (
                    page_information["url"]
                ),
                "source_text": (
                    page_information["extract"]
                ),
                "answer_guidance": (
                    answer_guidance
                )
            }

        page_information = (
            _lookup_game_information(
                clean_game_name
            )
        )

        if page_information is None:
            return {
                "found": False,
                "game_name": clean_game_name,
                "request_type": (
                    clean_request_type
                ),
                "error": (
                    "No relevant Wikipedia page "
                    "was found for this game."
                ),
                "fallback": (
                    "Tell the user that reliable "
                    "Wikipedia information was not "
                    "found. Do not invent game rules."
                )
            }

        source_text = (
            page_information["extract"][
                :MAX_GAME_EXTRACT_LENGTH
            ]
        )

        if clean_request_type == "overview":
            answer_guidance = (
                "Answer in the user's language. "
                "Give a concise overview in at most "
                "6 short sentences. Explain what type "
                "of game it is and its main objective. "
                "Use only source-supported information. "
                "Do not copy the source word for word. "
                "Mention the Wikipedia source once "
                "at the end."
            )

        elif clean_request_type == "how_to_play":
            answer_guidance = (
                "Answer in the user's language. "
                "Explain clearly how the game is played. "
                "Start with the main objective, then "
                "explain the players or teams, the "
                "controlled character, basic progression "
                "and how the game is won. Keep the answer "
                "concise and beginner-friendly. Use only "
                "source-supported information. Do not "
                "mention internal tool names. Mention the "
                "Wikipedia source once at the end."
            )

        else:
            answer_guidance = (
                "Answer in the user's language. "
                "Give at most 5 short beginner tips "
                "based only on mechanics supported "
                "by the source. Do not claim that the "
                "strategy is optimal, current or "
                "patch-specific. Do not mention internal "
                "tool names. Mention the Wikipedia source "
                "once at the end."
            )

        return {
            "found": True,
            "game_name": clean_game_name,
            "request_type": clean_request_type,
            "source_title": (
                page_information["title"]
            ),
            "source_url": (
                page_information["url"]
            ),
            "source_text": source_text,
            "answer_guidance": answer_guidance
        }

    except requests.exceptions.Timeout:
        return {
            "found": False,
            "game_name": clean_game_name,
            "term": clean_term,
            "request_type": clean_request_type,
            "error": (
                "Wikipedia did not respond "
                "within the time limit."
            ),
            "fallback": (
                "Tell the user that Wikipedia "
                "is temporarily unavailable."
            )
        }

    except requests.exceptions.ConnectionError:
        return {
            "found": False,
            "game_name": clean_game_name,
            "term": clean_term,
            "request_type": clean_request_type,
            "error": (
                "Could not connect to Wikipedia."
            ),
            "fallback": (
                "Tell the user that the online "
                "lookup is unavailable."
            )
        }

    except requests.exceptions.HTTPError as error:
        return {
            "found": False,
            "game_name": clean_game_name,
            "term": clean_term,
            "request_type": clean_request_type,
            "error": (
                "Wikipedia returned an HTTP error: "
                f"{error}"
            ),
            "fallback": (
                "Tell the user that Wikipedia "
                "could not be accessed."
            )
        }

    except requests.exceptions.JSONDecodeError:
        return {
            "found": False,
            "game_name": clean_game_name,
            "term": clean_term,
            "request_type": clean_request_type,
            "error": (
                "Wikipedia returned an invalid "
                "JSON response."
            ),
            "fallback": (
                "Do not invent information."
            )
        }

    except requests.exceptions.RequestException as error:
        return {
            "found": False,
            "game_name": clean_game_name,
            "term": clean_term,
            "request_type": clean_request_type,
            "error": (
                "Unexpected network error: "
                f"{error}"
            ),
            "fallback": (
                "Tell the user that the online "
                "lookup is temporarily unavailable."
            )
        }

    except Exception as error:
        return {
            "found": False,
            "game_name": clean_game_name,
            "term": clean_term,
            "request_type": clean_request_type,
            "error": (
                "Unexpected game lookup error: "
                f"{error}"
            ),
            "fallback": (
                "Tell the user that the information "
                "could not be retrieved. Do not "
                "invent an answer."
            )
        }


game_guide_lookup_tool = Tool(
    name="game_guide_lookup",

    description=(
        "Automatically searches Wikipedia for reliable "
        "information about real video games and terms "
        "specific to those games. Always use this tool "
        "when the user asks what a real game is, how it "
        "is played, for general beginner advice, or what "
        "a game-related term, mechanic or abbreviation "
        "means. For a follow-up question about a term, "
        "use the real game most recently discussed in "
        "the conversation as game_name and use "
        "request_type term_explanation. The user does "
        "not need to explicitly request an online search. "
        "Do not answer only from memory when this tool "
        "is available. Do not use it for actions inside "
        "the fictional adventure. Do not use it for live "
        "data, current rankings, patch-specific builds "
        "or the current competitive meta."
    ),

    parameters={
        "type": "object",

        "properties": {
            "request_type": {
                "type": "string",
                "enum": [
                    "overview",
                    "how_to_play",
                    "beginner_strategy",
                    "term_explanation"
                ],
                "description": (
                    "Use overview for general game "
                    "information, how_to_play for basic "
                    "gameplay, beginner_strategy for "
                    "general beginner advice and "
                    "term_explanation for any term, "
                    "mechanic or abbreviation from a "
                    "real video game."
                )
            },

            "game_name": {
                "type": "string",
                "description": (
                    "The real video game mentioned by "
                    "the user. For a follow-up question, "
                    "use the most recently discussed "
                    "real game from the conversation."
                ),
                "default": ""
            },

            "term": {
                "type": "string",
                "description": (
                    "The game-related word, expression, "
                    "mechanic or abbreviation to explain. "
                    "Use an empty string when request_type "
                    "is not term_explanation."
                ),
                "default": ""
            }
        },

        "required": [
            "request_type"
        ]
    },

    callback=game_guide_lookup
)