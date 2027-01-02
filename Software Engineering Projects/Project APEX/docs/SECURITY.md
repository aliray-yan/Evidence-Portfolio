# Local security and privacy — Phase 1

Default startup binds 127.0.0.1. Any non-loopback host requires explicit --lan and a nonempty pairing token. The LAN helper binds 0.0.0.0 by default; pass -ServerAddress with a specific Wi-Fi IPv4 address to restrict listening. Do not forward the port, run this on a public network, or disable the firewall.

All mutation routes and connection tests require Authorization: Bearer <token> when configured. Native WebSocket ingestion uses the same header. Public configuration never returns the token. CLI pairing display is intentional local onboarding; ordinary logs use warning level and validation errors omit request inputs. The LAN helper keeps a random 96-bit token in ignored .local/pairing-token.txt and reuses it across restarts. Delete/replace that local file while stopped to rotate it, then update the phone's token and tap Reconnect. Secrets are absent from committed code, browser bundles and APKs.

Browser Origin is checked against Host on mutation requests and WebSocket upgrades. No permissive CORS. Native clients may omit Origin. Bodies/messages are limited to 64 KiB; batches to 64; concurrent streams to eight; client mutation/stream messages to 100 per second per address with a bounded rate-counter map. SQL is parameterized. No destructive API, shell filters or arbitrary query execution exists.

SQLite uses foreign keys, WAL, FULL synchronization and a transaction for each batch. ACK follows commit. Errors surface as storage_unavailable_no_ack, and health exposes counters. Persistence remains dependent on local disk/filesystem guarantees; this is not a zero-data-loss claim.

## Trust boundaries and current limitations

- LAN uses plain HTTP/WebSocket. Pairing does not encrypt traffic; use only a trusted home/development network. TLS provisioning is deferred.
- Session lists and telemetry reads are accessible to devices that can reach the service. Pairing protects writes, not multi-user read isolation.
- The token is shared by trusted local clients. There is no per-device ownership, token revocation UI, or multi-tenant support.
- The token file is protected by ordinary local account/file permissions, not a platform credential vault. Keep the checkout private.
- Optional USB development provisioning stores the token in Android app-private files with mode 600. Only debug builds read it. It is not a resource in the APK and is not transmitted to a third party. Runtime settings can be entered manually instead.
- Rate limits and active-stream/storage failure counters reset after restart. Per-session rejected/duplicate counts are stored; missing counts are derived. Malformed WebSocket messages without a validated session identity increment the global rejected counter.
- No replay, export or delete API exists yet; stop the service before manually managing/backing up storage.
- No external analytics, cloud uploads, OpenRouter calls, personal identity or device-location collection. AI is explicitly disabled and unimplemented.
