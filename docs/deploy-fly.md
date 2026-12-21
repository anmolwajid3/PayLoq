# Deploy to Fly.io (PL-10)

This runbook deploys the API and the web app as two Fly.io apps. Steps marked **you** need your
Fly account, a password or a key, and must be run by you. Nothing here creates apps or secrets
by itself.

## What the hosted version does differently

- `PAYLOQ_DEPLOYED=1` makes the API refuse to start with the demo login (`payloq` / `payloq`) or
  the default JWT secret.
- The data (SQLite database and run files) lives on a Fly volume at `/data`.
- The login page is not prefilled (`VITE_DEMO_LOGIN=0`).
- Chat needs a model. There is no local Ollama on Fly. See "Chat model" below.

## Before you start

- **you:** install the Fly CLI (`brew install flyctl`) and sign in: `fly auth login`.
- **you:** choose a login and a JWT secret, and keep them in a password manager.
- Check that the app names `liquidity-lab-api` and `liquidity-lab-web` are free, or pick new names
  and change them in `fly.api.toml`, `fly.web.toml` and `PAYLOQ_CORS_ORIGINS` / `VITE_API_BASE`.

## 1. Create the API app and its volume

From the repository root:

```bash
fly apps create liquidity-lab-api
fly volumes create payloq_data --size 1 --app liquidity-lab-api --region arn
fly secrets set --app liquidity-lab-api \
  PAYLOQ_AUTH_USERNAME=<your-login> \
  PAYLOQ_AUTH_PASSWORD=<your-password> \
  PAYLOQ_JWT_SECRET=<long-random-string>
```

**you:** run the `fly secrets set` line yourself, with your own values.

## 2. Deploy the API

```bash
fly deploy --config fly.api.toml --dockerfile apps/api/Dockerfile
```

Check it: `https://liquidity-lab-api.fly.dev/docs` should load. If the app refuses to start, the
logs (`fly logs --app liquidity-lab-api`) name the setting that still uses the demo value.

## 3. Create and deploy the web app

```bash
fly apps create liquidity-lab-web
cd apps/web
fly deploy --config ../../fly.web.toml
cd ../..
```

Check it: `https://liquidity-lab-web.fly.dev` should show the login page.

## Chat model

The chat needs a model, and the hosted API has no local Ollama. Options:

- **OpenRouter (paid per question):** not wired yet. The current OpenRouter adapter refuses any
  scenario that is not in the synthetic list, so it needs a decision about that guard first.
- **No chat on the hosted version** until that decision is made. Generation and the PDF and Excel
  exports still work without a model, since ready-made scenarios need no model.

## Checks after deploying

1. Log in with your new login (not the demo one).
2. Generate a ready-made run, open it, and export the PDF and Excel.
3. Check that the run's Files list includes the client files.

## Rolling back

`fly releases --app liquidity-lab-api` lists earlier versions. `fly deploy --image <previous-image>`
redeploys one. The volume keeps its data across deploys.
