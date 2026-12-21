---
tags: [web, deployment, netlify]
category: source
---

> **SUPERSEDED:** Benchify moved from Netlify to self-hosted Docker + Nginx behind Cloudflare Anycast Tunnel (`docker/archive/deploy_web.sh`). See [[entities/self-hosted-web-deployment]].

# Source: Web Deployment Guide

Synthesized from `raw/docs/web/tanstack-start-deploy-official.md`.

## Takeaways

- **Netlify Serverless**: Deployed as a serverless TanStack Start app on Netlify (project `autoresearch`).
- **Plugin Integration**: Uses the `@netlify/vite-plugin-tanstack-start` for automatic zero-config deployment.
- **Environment Management**: Client-side (VITE_) and server-side environment variables are managed directly in Netlify site settings.

## Related

- [[entities/web-app]]
