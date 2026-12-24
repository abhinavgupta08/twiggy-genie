# MCP Integration Guide

## Endpoint

- **Local:** `http://127.0.0.1:8000/mcp`
- **Production (Render):** `https://<your-backend>.onrender.com/mcp`
- **Transport:** Streamable HTTP (`stateless_http=True`, official MCP Python SDK `1.30.0`)
- **Authentication:** `Authorization: Bearer <token>` on every request (unauthenticated requests return `401 Unauthorized` JSON).

## Obtaining a Bearer Token

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

## Connecting with MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

1. Select **Transport Type:** `Streamable HTTP`.
2. Enter **URL:** `http://127.0.0.1:8000/mcp` (or deployed Render URL).
3. Add Header: `Authorization: Bearer <token>`.
4. Click **Connect** → verify **Tools** lists exactly:
   `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

## Connecting from Claude Desktop / Cursor (remote HTTP)

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://<your-backend>.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer twg_YOUR_EVAL_TOKEN"
      }
    }
  }
}
```

## Verified Interoperability

- Tested end-to-end with the official Python SDK `streamablehttp_client` + `ClientSession` in [test_mcp_streamable_http.py](file:///d:/acciojob/Twiggy%20Genie/backend/tests/test_mcp_streamable_http.py) (all 8 tools, 401 rejection, allergen trap rejection, confirmation replay rejection, cross-user isolation).
- Tested across 38 executed intents in [run_local_mcp_eval.py](file:///d:/acciojob/Twiggy%20Genie/evaluation/run_local_mcp_eval.py).
- **Pending:** Manual verification in MCP Inspector UI against the deployed public Render URL once deployed.
