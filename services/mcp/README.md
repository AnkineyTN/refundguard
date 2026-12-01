# services/mcp

MCP server (stdio) that lets an outside agent, for example Kiro, call Thật Không? It is a thin wrapper over the running HTTP API (`docs/contracts/api.md`). It holds no business logic.

## Tools

| Tool | Who | Calls | Returns |
|---|---|---|---|
| `verify_claim(shop_id, order_code)` | buyer side, no login | `POST /api/buyer/shops/{shop_id}/order-lookup` (19) | the shop's request link `{TK_BASE_URL}/s/{shop_id}`, the order lines (name, quantity, has an open request), a Vietnamese instruction. Errors: `order_not_found`, `lookup_locked` with `retry_after_s`, `request_exists` |
| `create_trial_order()` | seller | login (2), `POST /api/seller/orders/trial` (11) | order code and lines |
| `get_verdict(order_code)` | seller | `GET /api/seller/requests?order_code=` (13), then `GET /api/seller/requests/{id}` (14) for the newest request | per line: status, label, score, `quantity`, `line_value_vnd`, `summary_vi`, `reply_drafts`, the seller's decision |

`get_verdict` copies fields from an allow-list. It never returns the buyer's name or email, or a signed image URL (`AGENTS.md` rule 9). The AI only suggests; the seller decides (rule 11).

Errors come back as data: `{"error": "<code>", "message_vi": "...", "retry_after_s": 420}`. A missing variable gives `missing_config` and does not stop the server.

## Environment

| Variable | Needed by | Meaning |
|---|---|---|
| `TK_BASE_URL` | all tools | for example `https://<id>.cloudfront.net` |
| `TK_SELLER_PHONE`, `TK_SELLER_PASSWORD` | `create_trial_order`, `get_verdict` | the seller account (a trial account works) |

The seller cookie `tk_seller` lives in process memory only. On `401` the client logs in again once.

## Use with Kiro

1. Create `.kiro/settings/mcp.json` with the content below (the planned `.kiro/settings/mcp.json.example` could not be written by the agent, see `tasks/C6.report.md`).
2. Fill in the three variables. Never commit `mcp.json`; it holds the password.

   ```json
   {
     "mcpServers": {
       "thatkhong": {
         "command": "uv",
         "args": ["run", "--directory", "services/mcp", "python", "-m", "app.server"],
         "env": {
           "TK_BASE_URL": "",
           "TK_SELLER_PHONE": "",
           "TK_SELLER_PASSWORD": "<placeholder>"
         }
       }
     }
   }
   ```

3. In Kiro call, in order: `create_trial_order`, then `verify_claim` with the shop id and the order code, then the buyer photographs the item on a phone through the shop link, then `get_verdict`.

## Development

```bash
cd services/mcp && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

Tests run offline: `httpx.MockTransport` plays the API, and responses are checked against `contracts/generated/bundle.schema.json`. The package pins `mcp<2` because it uses `mcp.server.fastmcp.FastMCP`.
