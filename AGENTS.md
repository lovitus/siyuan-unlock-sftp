# Project preferences

- The user’s default GitHub owner is `lovitus`. This project publishes to `lovitus/siyuan-unlock-sftp`.
- Track stable releases of `appdev/siyuan-unlock` through scheduled GitHub Actions. Follow an in-flight build with one temporary Codex heartbeat; remove it after release verification.
- 仅维护和发布桌面端（Windows、macOS、Linux）、Android 和 GHCR 容器。iOS 不跟踪、不构建、不发布，也不作为发布验收条件。
- Require an explicit SFTP path. Preserve the upstream build matrices for the supported platforms.
- Source changes for release builds belong in `patches/sftp/` and `overlays/`; builds clone the official version tag via `scripts/prepare-sftp-source.sh`.
