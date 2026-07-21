import logging
import random

from tools.tool import Tool

logger = logging.getLogger(__name__)


def dice_roll(sides: int):
    """
    Rolls a dice with the given number of sides.
    """

    if not isinstance(sides, int):
        return (
            "Eroare: numărul de fețe trebuie "
            "să fie un număr întreg."
        )

    if sides < 2:
        return (
            "Eroare: zarul trebuie să aibă "
            "cel puțin 2 fețe."
        )

    result = random.randint(
        1,
        sides
    )

    logger.info(
        "Rezultatul aruncării zarului cu %d fețe: %d",
        sides,
        result
    )

    return result


# Tool exposed to the agent.
dice_roll_tool = Tool(
    name="dice_roll",
    description=(
        "Rolls a dice with a specified number of sides "
        "and returns the result."
    ),
    parameters={
        "type": "object",
        "properties": {
            "sides": {
                "type": "integer",
                "description": (
                    "The number of sides of the dice, "
                    "for example 6 or 20."
                )
            }
        },
        "required": [
            "sides"
        ]
    },
    callback=dice_roll
)