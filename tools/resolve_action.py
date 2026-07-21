import random

from tools.tool import Tool


ALLOWED_DIFFICULTIES = {
    8,
    12,
    16,
    20
}

ALLOWED_MODIFIERS = {
    -2,
    0,
    2
}

DEFAULT_MODIFIER_REASON = (
    "No confirmed advantage or disadvantage."
)


def resolve_action(
    action: str,
    difficulty: int,
    difficulty_reason: str,
    modifier: int = 0,
    modifier_reason: str = DEFAULT_MODIFIER_REASON
) -> dict:
    """
    Resolves an uncertain action with a d20 roll.

    The model extracts the action from the player's message
    and selects the difficulty and modifier according to the
    rules defined in game_rules.md.
    """

    # Validate that the action is a non-empty string
    if not isinstance(action, str) or not action.strip():
        return {
            "error": "Action cannot be empty."
        }

    # Validate that difficulty is an integer
    if type(difficulty) is not int:
        return {
            "error": "Difficulty must be an integer."
        }

    # Only the difficulties defined by the rules are accepted
    if difficulty not in ALLOWED_DIFFICULTIES:
        return {
            "error": (
                "Difficulty must be one of: "
                "8, 12, 16 or 20."
            )
        }

    # The model must explain the chosen difficulty
    if (
        not isinstance(difficulty_reason, str)
        or not difficulty_reason.strip()
    ):
        return {
            "error": (
                "A difficulty reason must be provided."
            )
        }

    # Validate that modifier is an integer
    if type(modifier) is not int:
        return {
            "error": "Modifier must be an integer."
        }

    # Only -2, 0 or +2 are accepted
    if modifier not in ALLOWED_MODIFIERS:
        return {
            "error": (
                "Modifier must be -2, 0 or 2."
            )
        }

    # If the reason is missing for modifier 0,
    # fall back to the default explanation
    if (
        not isinstance(modifier_reason, str)
        or not modifier_reason.strip()
    ):
        if modifier == 0:
            modifier_reason = DEFAULT_MODIFIER_REASON
        else:
            return {
                "error": (
                    "A confirmed modifier reason must "
                    "be provided."
                )
            }

    # An advantage or disadvantage requires a confirmed
    # reason, not the default explanation
    if (
        modifier != 0
        and modifier_reason.strip()
        == DEFAULT_MODIFIER_REASON
    ):
        return {
            "error": (
                "A confirmed reason is required when "
                "the modifier is not 0."
            )
        }

    # Roll a 20-sided die
    dice_roll = random.randint(1, 20)

    # Compute the final score
    total_score = dice_roll + modifier

    # Determine the outcome of the action
    if dice_roll == 1:
        success = False
        outcome = "critical_failure"

    elif dice_roll == 20:
        success = True
        outcome = "critical_success"

    elif total_score >= difficulty:
        success = True
        outcome = "success"

    else:
        success = False
        outcome = "failure"

    return {
        "action": action.strip(),
        "difficulty": difficulty,
        "difficulty_reason": difficulty_reason.strip(),
        "dice_roll": dice_roll,
        "modifier": modifier,
        "modifier_reason": modifier_reason.strip(),
        "total_score": total_score,
        "success": success,
        "outcome": outcome
    }


resolve_action_tool = Tool(
    name="resolve_action",

    description=(
        "Resolves any possible, meaningful and uncertain "
        "player action using a d20. The player may describe "
        "the action freely and the action may belong to any "
        "game genre. Do not use this tool for automatic or "
        "clearly impossible actions. Use difficulty 8 for "
        "easy, 12 for moderate, 16 for difficult and 20 for "
        "very difficult actions. Use modifier 2 only for a "
        "confirmed relevant advantage and -2 only for a "
        "confirmed relevant disadvantage. When no confirmed "
        "advantage or disadvantage is known, immediately use "
        "modifier 0 and do not ask the player to choose a "
        "modifier. Never invent abilities, objects, experience, "
        "injuries or disadvantages."
    ),

    parameters={
        "type": "object",

        "properties": {
            "action": {
                "type": "string",
                "description": (
                    "A concise description extracted from "
                    "the player's freely written action."
                )
            },

            "difficulty": {
                "type": "integer",
                "enum": [
                    8,
                    12,
                    16,
                    20
                ],
                "description": (
                    "Difficulty based on the action and "
                    "environment: 8 easy, 12 moderate, "
                    "16 difficult or 20 very difficult."
                )
            },

            "difficulty_reason": {
                "type": "string",
                "description": (
                    "A short explanation of why the selected "
                    "difficulty fits the action and current "
                    "environment."
                )
            },

            "modifier": {
                "type": "integer",
                "enum": [
                    -2,
                    0,
                    2
                ],
                "description": (
                    "Use 2 for a confirmed relevant advantage, "
                    "-2 for a confirmed relevant disadvantage "
                    "and 0 when neither is known. Do not ask "
                    "the player to choose the modifier."
                ),
                "default": 0
            },

            "modifier_reason": {
                "type": "string",
                "description": (
                    "The confirmed reason for the modifier. "
                    "When modifier is 0, use: "
                    "'No confirmed advantage or disadvantage.'"
                ),
                "default": DEFAULT_MODIFIER_REASON
            }
        },

        "required": [
            "action",
            "difficulty",
            "difficulty_reason"
        ]
    },

    callback=resolve_action
)