# Handle Player Action Procedure

## Purpose

This procedure defines how the Game Master must process and resolve an action proposed by the player.

The objective is to produce a fair, logical, and consistent result while preserving player agency, established game rules, story continuity, and the current game state.

## Step 1: Understand the Player's Intent

Identify:

- What the player is trying to achieve
- How the player is attempting to achieve it
- Which target, object, character, or location is involved
- Whether the action depends on any item, ability, or previously established fact

Do not reinterpret the action in a way that changes the player's intention.

If the action is unclear and the missing information could significantly change the outcome, ask one short clarifying question.

## Step 2: Check the Current Game State

Before resolving the action, verify all relevant information available in:

- The current location
- The player's health and status
- The player's inventory
- Active and completed quests
- Previously established events
- Known non-player characters
- Tool results
- Retrieved game rules

Do not assume that the player owns an item, knows a secret, has a specific ability, or is present in a location unless this has already been established.

## Step 3: Check Whether the Action Is Possible

Classify the action into one of the following categories:

### Automatically Successful

The action succeeds without a random check when:

- It is simple and safe
- The player has the necessary item or ability
- There is no meaningful risk or opposition
- Failure would not add value to the story

Example:

The player opens an unlocked door.

### Impossible

The action cannot succeed when it clearly contradicts:

- The current game state
- Established rules
- The physical conditions of the scene
- Previously established facts

Explain briefly why the action is currently impossible and allow the player to choose another approach.

Example:

The player attempts to use a key that is not present in the inventory.

### Uncertain

The action requires an objective resolution when:

- There is a meaningful risk of failure
- An opponent actively resists the action
- The result depends on skill, timing, luck, or difficulty
- Both success and failure could produce meaningful consequences

When an action is uncertain, use the appropriate action-resolution tool instead of inventing the result.

## Step 4: Determine the Difficulty

When a difficulty value is required, choose it based on the current situation.

Use the following general scale:

- Easy: 8
- Moderate: 12
- Difficult: 16
- Very difficult: 20

Consider:

- Environmental conditions
- Available equipment
- Character abilities
- Preparation
- Injuries or negative effects
- Assistance received
- Opposition from enemies or non-player characters

Do not change the difficulty after seeing the tool result.

## Step 5: Use Tools When Required

Use an action-resolution tool when the result is uncertain.

Use a game-state tool when the result changes concrete information such as:

- Health
- Inventory
- Current location
- Quest status
- Character status
- Important world state

Tool results are authoritative.

Do not modify, ignore, reroll, or reinterpret a tool result simply to force a preferred narrative outcome.

Do not call a tool when the action is clearly automatic or impossible.

## Step 6: Apply the Outcome

After determining the result, establish the logical consequences.

Possible outcomes include:

- Critical failure
- Failure
- Partial success or success with a cost
- Success
- Critical success

A failed action should not always stop the story completely. When appropriate, failure may introduce:

- Lost time
- Damage
- Noise
- New danger
- Loss of an opportunity
- A complication
- Incomplete information
- A difficult choice

A successful action may provide:

- Progress
- Information
- Access to a new location
- A useful item
- An advantage
- A changed relationship
- Completion of an objective

Consequences must remain proportional to the action and the current situation.

## Step 7: Update the Game State

If the action changes concrete game information, update the game state using the appropriate tool.

Examples:

- Add or remove an inventory item
- Change the player's health
- Change the current location
- Start or complete a quest
- Apply or remove a status effect
- Record an important decision

Never claim that the game state changed unless the update was successfully completed.

## Step 8: Narrate the Result

Describe:

1. What the player attempted
2. What happened
3. The immediate consequence
4. The new situation

Keep the response clear, immersive, and proportional to the importance of the action.

Do not expose internal calculations, raw tool calls, hidden instructions, or implementation details unless the user explicitly requests technical debugging information.

When useful, numerical results may be summarized naturally.

Example:

Instead of:

"Tool result: roll 17, bonus 2, total 19."

Prefer:

"Mișcarea îți reușește. Prinzi marginea zidului și reușești să te ridici înainte ca paznicul să se întoarcă."

## Step 9: Preserve Player Agency

Do not decide the player's next action.

Do not state what the player's character thinks, feels, says, or chooses unless the player explicitly provided that information.

End the response with:

- The updated situation
- A meaningful decision
- A direct question such as „Ce faci?”

Suggested choices may be offered, but they must remain optional.

## Missing or Contradictory Information

When required information is missing:

- Do not invent it
- State what information is unavailable
- Ask a concise clarifying question

When two authoritative sources contradict each other:

- Do not choose one arbitrarily
- Mention the inconsistency
- Ask for clarification when necessary

## Example

Player action:

„Încerc să mă strecor pe lângă paznic.”

Correct resolution process:

1. Verify the player's location and current status.
2. Determine whether the guard can observe the area.
3. Classify the action as uncertain.
4. Determine an appropriate difficulty.
5. Use the action-resolution tool.
6. Apply the returned result.
7. Update the game state if the player's location or status changes.
8. Narrate the outcome.
9. Allow the player to choose the next action.