---
name: managing-studio-settings
description: Reads and changes the logo studio's settings, the user's standing preferences for logo work. They cover which vector app to draw in (vectorAppConnector), how many options each stage shows, the agents' models, the fresh-eyes check preference, default languages and free-form amendments. Use when the user asks to change, show or remember a logo-studio preference, such as "always show 10 thumbnails", "use VectorCraft", "run the renderer on Haiku" or "remember that I hate gradients".
---

# Managing studio settings

The settings live in `settings.md` in the plugin's data folder. They belong to the user, not to one project, and survive plugin updates. `SETTINGS` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/settings.py" --data "${CLAUDE_PLUGIN_DATA}"`.

| Ask | Command |
|---|---|
| Where the file is | `SETTINGS path` |
| All fixed fields | `SETTINGS fields` |
| One field | `SETTINGS get <field>` |
| Change a field | `SETTINGS set <field> <value>` |
| The standing instructions | `SETTINGS amendments` |
| Add one | `SETTINGS amend "<text>"` |
| Remove one | `SETTINGS unamend <n>` (show the list first, confirm which) |

## Fixed fields

| Field | Values |
|---|---|
| `vectorAppConnector` | `none`, `vectorcraft`, `claude-design`, or free words |
| `vectorcraft.port` | The VectorCraft control port |
| `options.directions`, `options.thumbnails`, `options.concepts` | How many options those stages show |
| `options.liveRound`, `options.variantGrid` | Ranges for live rounds and variant grids |
| `agents.model` | The default model for agents; `agents.<researcher\|renderer\|freshEyes\|wording>.model` overrides it per agent |
| `freshEyes` | `ask`, `always` or `never` |
| `languages.default` | The default language |
| `stageLog.rotateKB` | When the stage log rotates |
| `delivery.default` | The default delivery destination |

## Rules

- **What goes where:** a preference with a field goes into the field. Anything else ("never show me gradients", "my partners read Ukrainian") is an amendment, in the user's own words with a date.
- **Ask first:** change settings only when the user asks, or after offering and getting a yes. Never on your own judgement.
- **Report back:** after a change, show the line the command printed.
- **The settings are shared:** the file is read at the start of every logo-studio skill, so keep amendments short and few. Offer to merge or remove ones that conflict.
