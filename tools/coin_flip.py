import logging
import random

from tools.tool import Tool

logger = logging.getLogger(__name__)


def coin_flip():
    result=random.choice(["Cap", "Pajura"])
    logger.info("Rezultatul aruncarii monedei: %s", result)
    return result

# Tool exposed to the agent.
coin_flip_tool = Tool(
    name="coin_flip",
    description="Simulates a coin flip and returns the result (Cap or Pajura)." ,
    parameters={
        "type": "object" ,
        "properties": {},
        "required" : []

    } ,
    callback=coin_flip
)
