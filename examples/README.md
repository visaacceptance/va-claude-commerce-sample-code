# examples

Four vertical demos, each running the shopping agent over one catalog: `retail/` (ACME),
`travel/` (ACME Travel), `telecom/` (ACME Mobile), and `entertainment/` (ACME Tickets).
`python scripts/run_demo.py <vertical>` starts one; each vertical's README lists its ports,
prompts to try, and what it adds to the libraries.

## Layout

| Path | Contents |
|---|---|
| `demo_common/` | Host code the four APIs share: app and middleware (`host.py`), session store (`sessions.py`), storefront routes (`storefront.py`), memory routes and fixture seeder (`memory.py`), mock-backend helpers (`*_fixtures.py`) |
| `web-shared/` | The npm package the web apps import: the API client, the session and turn hooks, the event types (`protocol.ts` mirrors `commerce_common/streaming.py`), the transcript and inspector components, shared primitives and icons, and the storefront app frame (`storefront/`) |
| `package.json` | The npm workspace: `web-shared` plus every `*/storefront-web` (`npm ci` installs all of them) |
| `<vertical>/api/` | One FastAPI process: the mock backend, the agent config (`agent_config.py`), and the vertical's own routes and presentation extensions |
| `<vertical>/data/` | The fixtures the backend loads, listed in the vertical's README |
| `<vertical>/storefront-web/` | The Next.js app: this vertical's cards, views, and tokens over `web-shared` |

Sessions and carts live in one process's memory in `demo_common`, so the
examples run one worker.

`web-shared` holds the session, streaming, and rendering plumbing once. Each app holds its
own components: `components/generative/` has one entry per presentation tool, typed by the
app's `lib/types.ts`, so the four frontends are four builds of the same payload schemas
(`shopping_agent/tools/presentation.py`); a
deployment's frontend is a fifth.

## Showcase pages

Every web app serves `/showcase`, which renders each of its components from
`lib/showcase-fixtures.ts`; it needs neither the API nor a key, and `run_demo.py` prints
the storefront's showcase URL when the demo is up. Open it when changing a component.

## Identity

A storefront session starts by naming a profile from `data/users.json` (`POST /api/session`).
Every later request carries
only the session id, in `X-Session-Id`, and the routes read the principal from it.

## Environment variables

| Variable | Effect | Read in | Default |
|---|---|---|---|
| `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` | Chat credentials; the environment wins over `<vertical>/.env`, which wins over the repo-root `.env` | `demo_common/host.py` | unset (client credential chain) |
| `COMMERCE_DEMO_AUTH` | `sdk` skips the `.env` files and clears the key variables so the client's credential chain is used; `run_demo.py --federated` sets it | `demo_common/host.py` | unset |
| `DEMO_ALLOWED_HOSTS` | Comma-separated Host values the API answers to besides `localhost` and `127.0.0.1` | `demo_common/host.py` | unset |
| `DEMO_LOG_LEVEL` | `INFO` writes one line per model call; `DEBUG` adds each request and response | `demo_common/host.py` | `INFO` |
| `NEXT_PUBLIC_API_URL` | Where a web app sends its requests; `run_demo.py` sets it to the port the API came up on | `<app>/lib/api.ts` | `http://localhost:<API_PORT>` |

The API reads its variables at startup; a web app takes the `NEXT_PUBLIC_` values when it
is built or its dev server starts.
