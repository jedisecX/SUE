# SUE-Termux — Phase 1 (Chassis)

Modular local AI stack for Android/Termux. Phase 1 is the chassis only:
config, logging, event bus, module registry, SQLite/WAL storage, CLI.
**Zero external dependencies.**

## Run

    cd ~/sue_termux
    python sue.py                # interactive CLI
    python sue.py --health       # boot, JSON health report, exit
    python -m unittest discover tests -v

## What's proven

- Module contract enforced at registration (`ContractError` names the fault)
- Deterministic topological boot order from `DEPENDENCIES`
- Cycle + missing-dependency detection
- Failed module init rolls back already-booted modules in reverse
- WAL verified by reading back `PRAGMA journal_mode`, not assumed
- Android shared storage (`/sdcard`, `/storage/emulated`) refused outright
- Event handler exceptions isolated — one bad listener can't silence the bus
- Transactions commit/rollback correctly, reentrant-safe

## Adding a module

1. Subclass `SueModule` in `modules/<name>/`
2. Set `NAME`, `DEPENDENCIES`
3. Call `super().initialize(ctx)` first in `initialize()`
4. Add to `available` in `sue.py:build_modules()` and `config.json` → `modules.enabled`

Order resolves itself from `DEPENDENCIES`.

## Next: Phase 2 — Network Interface

`modules/network/` is scaffolded empty. It owns all egress:
`permissive_audit` policy, DNS + HTTPS checks, timeout/retry, allowlist,
audit rows into the `events` table, offline-mode fallback.
