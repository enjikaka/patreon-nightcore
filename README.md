# Nightcore Patreon API - Wasmtime/WAT

The Nightcore Patreon service (formerly Deno) as a hand-written WAT `wasi:http`
component, run with `wasmtime serve` in Docker.

## Build and run

```sh
docker build -t nightcore-patreon-wasm .
docker run --rm -p 8000:8000 \
  --env-file env.example \
  nightcore-patreon-wasm
```

The container runs `wasmtime serve -S cli,inherit-env` so the guest can read
environment variables. See `env.example` for the full list.

`PATREON_MOCK_ACTIVE` must be the exact string `true`. Then `GET /patron`
returns `204` without calling Patreon. Do not set this in production.

## Routes

| Route | Result |
| --- | --- |
| `GET /oauth/state?kind=p` or `kind=r` | sets an HttpOnly `nc_oauth_state` cookie and returns `{"state":"p.…"}` or `{"state":"r.…"}`. `kind=p` is the popup flow, `kind=r` is a full-page redirect. Requires an allowlisted `Origin`. |
| `POST /login` | exchanges an OAuth code. Body is `application/x-www-form-urlencoded` with `code`, `redirect_uri` (or `redirectUri`), `code_verifier`, and `state`. `state` must match the cookie. `redirect_uri` must be on `PATREON_REDIRECT_URIS`. The JSON response has `access_token`, `token_type`, `expires_in`, and `scope`, and never `refresh_token`. `Cache-Control: no-store`. |
| `GET /login` | `405`. The code is not accepted on the query string. |
| `GET /identity` | proxies the Patreon identity endpoint and returns Patreon JSON |
| `GET /patron` | `204` only when Patreon returns HTTP 200 and an included member of `PATREON_CAMPAIGN_ID` has at least one `currently_entitled_tiers` id listed in `PATREON_TIER_IDS`. `patron_status` is not the grant signal: a cancelled member who is still entitled until period end is granted, and an `active_patron` on a free or other tier is rejected. Otherwise `402`. Missing campaign or tier config is `500`. A truncated or unreadable Patreon body is `502`. |
| `OPTIONS *` | CORS preflight (`204`) |

The nightcore.app frontend (`enjikaka/nightcore-app`, `src/js/helpers/patreon-auth.js`) has to call `GET /oauth/state` with `credentials: 'include'`, send that `state` to Patreon (it still starts with `p.` or `r.`), add PKCE (`code_challenge` / `S256`), and `POST /login` with the verifier and the same credentials. Until that ships, login against this server returns 405 or 400.

CORS headers are only sent for these allowed origins:

- `https://nightcore.app`
- `http://localhost:3000`
- `http://localhost:1337`

## Layout

- `nightcore-api.wat` - the service. Patreon calls go through
  `wasi:http/outgoing-handler`; request bodies and small JSON checks are done by
  hand.
- `wit/nightcore.wit` - world = `wasi:http/proxy` + `wasi:cli/environment`.
- `tools/gen-strings.py` - generates the string table (data segments + `$S_*`/`$L_*`
  globals) for the WAT file.
