# Deploying To Fly.io

This project runs best on Fly.io as a single always-on worker machine.

## 1. Install and log in

1. Install `flyctl`: [https://fly.io/docs/flyctl/install/](https://fly.io/docs/flyctl/install/)
2. Log in:

```powershell
fly auth login
```

## 2. Create the Fly app

Pick a globally unique app name and create it once:

```powershell
fly apps create your-fly-app-name
```

Then update the `app` value in [fly.toml](C:/Users/benso/Benson/programming_projects/chameleon-bot/fly.toml) to match that name.

The config is set to deploy in the Sydney region (`syd`). Change `primary_region` if you want a different one.

## 3. Set secrets

This bot needs these Fly secrets:

```powershell
fly secrets set DISCORD_TOKEN=your_token_here --app your-fly-app-name
fly secrets set SUPABASE_URL=your_supabase_url --app your-fly-app-name
fly secrets set SUPABASE_KEY=your_supabase_key --app your-fly-app-name
```

Optional:

```powershell
fly secrets set GUILD_ID=your_test_guild_id --app your-fly-app-name
```

## 4. Deploy

Run this from the project directory:

```powershell
fly deploy --remote-only
```

## 5. Check the bot

Useful commands:

```powershell
fly status --app your-fly-app-name
fly logs --app your-fly-app-name
fly checks list --app your-fly-app-name
```

The app exposes a lightweight internal health endpoint at `/healthz`, which Fly uses for checks.

## Notes

- The bot is configured to keep `1` machine running at all times so it stays connected to Discord.
- Logs are written to stdout so they show up in `fly logs`.
- The app listens on port `8080` internally for Fly health checks only; the Discord bot itself still works as a background worker.
