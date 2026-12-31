# Garmin Sync

A read-only MCP server that lets a ChatGPT Dot answer questions about your Garmin
activities and sleep. It runs at home without a public address: OpenAI's
[Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
connects it to ChatGPT using outbound connections only.

```
ChatGPT / Dot  ->  OpenAI  <-  tunnel  ->  garmin-sync  ->  Garmin Personal API
```

Data is read live from Garmin and never stored here. What the tools return goes
to OpenAI, including health data and where activities started. The words used are defined in
[`GLOSSARY.md`](GLOSSARY.md).

| Tool | Returns |
|------|---------|
| `list_activities` | Activities with their key numbers, by date and type |
| `get_activity` | Totals, best efforts, time in zones, laps, the workout it followed, and a condensed time series; or part of the activity in finer detail |
| `list_sleep` | Score, times and stages per night |
| `get_sleep` | One night in detail, with HRV through the night |
| `get_training_context` | Resting heart rate, HRV and Body Battery per day, VO2 max, heart rate zones |

This is a personal project, not affiliated with Garmin or OpenAI.

## Setup

You need Docker with Compose.

1.  Create a [Garmin Personal API key](https://connect.garmin.com/app/settings/personalApiToken)
    and save it:

    ```sh
    (umask 077; mkdir -p ~/.config/garmin; read -rsp 'Key: ' k; printf %s "$k" > ~/.config/garmin/connect-personal-api-key)
    ```

2.  Create a [tunnel](https://platform.openai.com/settings/organization/tunnels) linked to
    your organization and your ChatGPT workspace, and a restricted
    [API key](https://platform.openai.com/settings/organization/api-keys) with Tunnels
    Read and Use. If you give it an expiry date, note it down. Save the key:

    ```sh
    (umask 077; mkdir -p ~/.config/garmin-sync; read -rsp 'Key: ' k; printf %s "$k" > ~/.config/garmin-sync/tunnel-key)
    ```

3.  Copy `.env.example` to `.env`, fill in the tunnel ID and your time zone, and start it:

    ```sh
    docker compose up -d --build
    ```

4.  While it runs, open [ChatGPT plugins](https://chatgpt.com/plugins) on the web, add a
    custom MCP server, and choose the connection **Tunnel** and **No authentication**.

Both containers start again after a reboot. `docker compose ps` shows both as `healthy` when
they are ready.

**Don't publish the server's port.** It has no login of its own: anyone who can reach it can
read your data. The tunnel reaches it without an open port.

## Upkeep

- **The Garmin key expires** after at most a year. Garmin sends an email a week before,
  and the tools then say that a new key is needed. Repeat step 1; no restart is needed.
- **The tunnel key can expire too**, if you gave it an expiry date. ChatGPT then can't reach the
  server, and `docker compose ps` shows the tunnel as `unhealthy` within a few minutes. Create
  and save a new key as in step 2, then run `docker compose restart tunnel`.
- **Tools changed?** Refresh the plugin in ChatGPT so that it sees the new list.
- **Something failed?** Every error, and every note about missing data, ends with a code
  such as `(ref 7f3a9c)`. Find that call, with its arguments and the Garmin request behind it:

  ```sh
  docker compose logs garmin-sync | grep 7f3a9c
  ```

  For a server bug, add `-A 60` to see the traceback. The log holds no health data.
- **No laps for an activity?** Garmin sometimes times out (HTTP 504) on activity files. The
  totals still work, and the laps may be back later the same day.

## Development

You need [uv](https://docs.astral.sh/uv/).

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run garmin-sync   # http://127.0.0.1:8000/mcp
```

The tests use invented data and need no key.

## License

[MIT](LICENSE)
