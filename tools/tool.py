class Tool:
    """
    A tool exposed to the LLM: its name, description and
    JSON-schema parameters (sent to the model), plus the
    Python callback actually invoked when the model calls it.
    """

    def __init__(
        self,
        name,
        description,
        parameters,
        callback
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.callback = callback
