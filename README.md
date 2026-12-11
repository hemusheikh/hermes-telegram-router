# Telegram Router for Hermes Agent

A Hermes Agent plugin that routes authorized private Telegram text to a configured model and reasoning effort for one turn. Premium routes ask for confirmation first. It does not include a spending cap or any model credits. Not affiliated with Nous Research or Telegram.

Compatibility with Hermes has only been checked offline. Run `--verify-host` before installation.

## Requirements

- Python 3.9 or later. Offline tests pass on Python 3.9, 3.10, 3.13 and 3.14. Both the local test runner and Hermes' managed runtime must meet this.
- Bash and `shasum`; the installer targets macOS and Linux. Offline tests (`--test`) were run on macOS 15 and Linux.
- An existing Hermes Agent installation exposing the private gateway methods and native OpenRouter one-turn model switch. Telegram private DM authorization and provider access are configured in Hermes separately.

## Check, configure and install

1. Extract the full archive. Run `bash install.sh --check` for hashes and shell syntax, then `bash install.sh --test` for offline tests. Neither installs the plugin nor contacts services.
2. Copy `config/routes.example.json` to `plugin/hermes-telegram-router/routes.json` in the extracted folder. Replace **every** `REPLACE_ME` with a model identifier supported by your provider and review costs and effort. Alternatively, set `HERMES_TG_ROUTER_CONFIG` to your own absolute file path. Set it for both the verification shell and the gateway process if using that option.
3. Run `bash install.sh --verify-host`. It imports the installed Hermes gateway and verifies the local interface and parser against your configured routes. It does not send Telegram messages or make model API calls, and a pass is not end-to-end proof. If runtime discovery needs help, set `HERMES_ROUTER_SOURCE_ROOT` and/or `HERMES_ROUTER_PYTHON` to appropriate absolute paths.
4. Only if the check passes and you want to proceed, run `bash install.sh --install`. It backs up and enables the plugin, refuses to overwrite an existing plugin of the same name, and does not restart Hermes. If you did not use an external configuration path, the packaged plugin directory (including your local `routes.json`) is copied into the installation.
5. Restart the gateway manually when idle. Test a known route in an authorized private text DM, using a model with a spending cap set in your provider account. `--disable` stops the plugin after a restart. `--restore` refuses to remove a changed installation; it preserves separately modified host config.

## JSON schema and matching

- `routes`: non-empty object keyed by route name. Each route requires a single model identifier and lowercase effort identifier that Hermes actually supports. `premium` is a JSON boolean; its default when absent is **true**.
- A route command is `/<name> <task>`. Route names match `^[a-z][a-z0-9-]{1,20}$`. Reserved: `model`, `help`, `start`, `stop`, `new`, `reset`, `status`, plus `approve`, `deny` and `cancel` to leave approval commands with the host. Unrecognized slash commands pass through.
- `keywords` is a list of literal strings matched case-insensitively on word boundaries. Optional `contains` is a list of case-folded substrings; optional `pattern` is a regular expression inside the same word boundaries. Only use patterns you trust and understand. Use `match_order` for explicit priority or omit it to use declaration order. A route omitted from `match_order` is still available explicitly.
- `fallback` can name a loaded route or be null. Null means unmatched text passes through. If you want previous-route follow-up matching on otherwise unmatched text, select a fallback route; premium follow-ups still require a fresh confirmation.
- The router reads the JSON at load time. Restart after editing. Missing, unreadable, malformed or invalid config disables routing entirely, leaves messages unchanged for Hermes, and logs why. It does not guess settings or choose a model. A file larger than 256 KiB or with duplicate keys is rejected. The example is deliberately inactive until filled in. The legacy fixture is for tests only; it is not a production configuration.

## Safety and limits

- Authorized private Telegram **text** only; no voice, media or group routing is provided.
- Premium approval is tied to the sender/chat and original task, expires after five minutes, and is not a guarantee of API cost or execution. Configure an independent spending cap.
- The host hook can **fail open** if Hermes skips it or catches callback failure; this plugin is **not** a hard security or dollar-budget boundary. Native one-turn rollback and restoration are best effort and depend on the host's private contracts.
- Live Hermes, Telegram, model availability, billing and message delivery were not verified in this release pass. Never use a local static check as proof of production compatibility.

## More tools

[Centro Command on Gumroad](https://centrofounder.gumroad.com)
