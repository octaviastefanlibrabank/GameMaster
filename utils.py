import tiktoken
def count_tokens(text: str) -> int:

    return len(tiktoken.encoding_for_model("gpt-3.5-turbo").encode(text))