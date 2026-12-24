# Skylight CGM Bridge

**Bringing blood glucose awareness into everyday family life.**

## Why I Created This Project

I wanted to create a simple way for my immediate family to be aware of my current blood glucose level without introducing another technology or adding another responsibility to their daily lives.

I didn't want them to have to:

- Install another application.
- Use another device.
- Visit another website.
- Change their existing routines.

Our Skylight Calendar is already a central part of our household, providing a shared view of our family's daily activities. Integrating my blood glucose readings into that existing experience seemed like a natural fit.

I also wanted this capability for my own benefit. Being able to take a quick glance at a device that is already visible in our home, without interrupting what I'm doing to pull out my phone, makes accessing this information a little more convenient.

The goal is not to introduce another device or application for managing diabetes, but rather to make information that is already available more visible, accessible, and seamlessly integrated into our everyday lives.

**Less technology to manage. Less friction. Greater awareness.**

Below is an actual photograph of my Skylight Calendar displaying
my latest Dexcom glucose reading, including the glucose value,
trend arrow, and reading timestamp.

<p align="center">
  <img src="docs/images/bgskylight-cropped.jpg"
       alt="Dexcom glucose reading displayed on a Skylight Calendar"
       width="400">
</p>

<p align="center">
  <em>Blood glucose information integrated into our everyday
  family calendar.</em>
</p>

## Overview

Skylight CGM Bridge is a self-hosted Python application that retrieves glucose readings from Dexcom Share and displays them on a Skylight Calendar. It creates and maintains a native all-day calendar event associated with a dedicated Skylight Label. There is no separate dashboard, inbound web server, or additional viewing application for family members.

An example event title (illustrative data):

```text
BG 125 mg/dL → | 12:00 PM
```

The title includes the glucose value, trend arrow, and local time of the sensor reading. The bridge updates the title as new information becomes available.

> [!IMPORTANT]
> This is an unofficial, supplemental display for general awareness, not a medical device, treatment decision tool, or replacement for Dexcom's official app, receiver, monitoring, or alarms. Values may be delayed, unavailable, or stale, including when the bridge or network fails. Always check the reading timestamp and use your official glucose monitoring system for treatment decisions and urgent alerts. Family members should not be expected to monitor this display for safety. Only share glucose information with people you choose to have access to it.

## Features

- Retrieves readings directly from Dexcom Share; no Nightscout or xDrip installation is required.
- Displays glucose in mg/dL, trend, and reading time through an existing Skylight Calendar.
- Uses one managed all-day event per local calendar day, with startup recovery and historical cleanup of bridge-owned events.
- Avoids unnecessary calendar updates when the display text has not changed.
- Handles missing, stale, and previous-day readings with explicit status text when detected.
- Uses retry backoff, authentication recovery, and rate-limit handling.
- Provides structured operational logging, a polling heartbeat, and graceful shutdown handling.
- Supports interactive local development and unattended Docker Swarm deployments using secrets and configs.
- Requires no database, persistent volume, or exposed network port.

## Architecture

```mermaid
flowchart LR
    G[Dexcom CGM and app] --> D[Dexcom Share]
    D --> B[Skylight CGM Bridge]
    C[Configuration] --> B
    S[Credentials] --> B
    B --> K[Skylight Cloud]
    K --> F[Skylight Calendar]
    B --> H[Local heartbeat and logs]
```

The bridge polls Dexcom and updates Skylight over outbound network connections. It does not store a local glucose history. The current managed event is recovered from Skylight after restart; credentials and configuration are supplied separately from the container image.

### Calendar event lifecycle

1. Determine the current date using the configured time zone.
2. Find the bridge-owned event for that date, or create it if none exists.
3. Once today's event is verified, remove eligible historical bridge-owned events within the configured management window.
4. Poll for glucose readings and update the title when necessary.
5. At the next local midnight, prepare the new day's event and clean up the previous day's managed event. Do not display yesterday's reading as today's data.

The event description contains the ownership marker `managed-by: skylight-cgm-bridge`. Ownership checks are designed to prevent modification or deletion of unrelated family events. Do not copy the marker into other events or manually remove it from an event managed by the bridge.

The design targets one running instance per managed calendar. Running multiple instances against the same target may result in conflicting updates or duplicate events.

## Prerequisites

- A Dexcom account and a working Dexcom Share setup. Share must be enabled with at least one follower; the bridge uses the glucose owner's account credentials, not the follower's credentials.
- A Skylight Calendar and an account authorized to manage its calendar events.
- A dedicated Skylight Label for the glucose display (for example, **Glucose Monitor**).
- Python 3.14 for the tested local development and container environment, or a Docker host capable of building the supplied image.
- Working outbound internet access and DNS resolution to both providers.

The initial implementation was developed using a Dexcom G7 in the US. Other sensor models, account types, regions, and device configurations have not been comprehensively validated.

## Configuration

Create `config.json` in the project root, or provide it through a Docker Swarm Config mounted at `/app/config.json`. Start from [config.example.json](config.example.json) if available, or copy this example:

```json
{
  "timezone": "America/Chicago",
  "poll_interval_seconds": 60,
  "dexcom": {
    "region": "us",
    "stale_after_minutes": 10
  },
  "skylight": {
    "frame_id": "YOUR_FRAME_ID",
    "category_ids": ["YOUR_CATEGORY_ID"],
    "event_title_prefix": "BG",
    "managed_since": "YYYY-MM-DD"
  },
  "retry": {
    "initial_seconds": 60,
    "maximum_seconds": 900,
    "auth_seconds": 300,
    "rate_limit_seconds": 300,
    "skylight_timeout_seconds": 30
  }
}
```

Replace all placeholders before running. Do not put passwords or usernames in this file. Keep your real `config.json` out of Git.

| Property | Example | Description |
| --- | --- | --- |
| `timezone` | `America/Chicago` | IANA time zone used for display timestamps and calendar-day rollover. |
| `poll_interval_seconds` | `60` | Time between normal polling cycles; does not change Dexcom's sensor reporting interval. |
| `dexcom.region` | `us` | Dexcom Share region. The underlying library also supports `ous` and `jp`; this project's regional compatibility should be verified before use. |
| `dexcom.stale_after_minutes` | `10` | Age threshold used to identify stale readings when available. |
| `skylight.frame_id` | Your frame ID | Skylight Calendar target, as a string. |
| `skylight.category_ids` | One or more Label IDs | Skylight refers to Labels as categories in its API. Use a dedicated Label. |
| `skylight.event_title_prefix` | `BG` | Prefix displayed in the managed event title. |
| `skylight.managed_since` | Initial local deployment date | ISO date (`YYYY-MM-DD`) from which historical managed events are searched. Set once, not in the future; retain it across restarts and upgrades. |
| `retry.initial_seconds` | `60` | Initial ordinary retry delay. |
| `retry.maximum_seconds` | `900` | Maximum ordinary exponential backoff delay. |
| `retry.auth_seconds` | `300` | Minimum authentication failure cooldown. |
| `retry.rate_limit_seconds` | `300` | Minimum rate-limit cooldown; a detectable server Retry-After may extend it. |
| `retry.skylight_timeout_seconds` | `30` | Skylight operation timeout. |

### Finding Skylight frame and Label IDs

Create your glucose Label in the official Skylight interface first. The [pyskylight 0.6.0 documentation](https://pypi.org/project/pyskylight/0.6.0/) describes the `get_frames()` and `get_categories(frame_id)` methods for discovery. With project dependencies installed, the following read-only example lists IDs and names when available. Run it locally, do not share its output publicly, and do not save credentials in the script.

```python
import asyncio
from getpass import getpass
from pyskylight import PasswordAuth, Skylight

async def main():
    email = input("Skylight email: ")
    password = getpass("Skylight password: ")
    async with Skylight(PasswordAuth(email, password)) as skylight:
        for frame in await skylight.get_frames():
            print("Frame:", frame.id, getattr(frame, "name", ""))
            for category in await skylight.get_categories(frame.id):
                print("  Label:", category.id, getattr(category, "label", getattr(category, "name", "")))

asyncio.run(main())
```

If multiple calendars are returned, confirm the target in your Skylight account before configuring the bridge. Do not automatically select the first frame in a multi-calendar account.

## Running locally

Clone the repository, enter its directory, create a virtual environment, and install its dependencies:

```bash
python -m venv .venv
```

Activate the environment:

```bash
# Linux/macOS
source .venv/bin/activate
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
python -m pip install -r requirements.txt
python main.py
```

Interactive credential entry is the default in a normal local environment. Ensure `CGM_CREDENTIAL_MODE` is not set to `secrets` if you want the interactive prompts. Press Ctrl+C to request graceful shutdown.

Running the main application modifies the configured Skylight calendar. Use a dedicated test target where appropriate. Do not run the local application while a deployed bridge is managing the same event.

## Docker image

Build the supplied Dockerfile from the repository root:

```bash
docker build --pull -t skylight-cgm-bridge:0.1.0 .
docker run --rm skylight-cgm-bridge:0.1.0 id
docker run --rm skylight-cgm-bridge:0.1.0 pip check
```

The image runs as a dedicated non-root user (UID/GID `10001`), includes a health check, and uses an allowlist to exclude personal configuration, credentials, and tests from the build context. It defaults to secrets-based authentication. The image tag above is a local build tag, not a claim that a published registry image or GitHub release exists.

## Docker Swarm and Portainer deployment

The recommended unattended deployment uses a single replica, Docker Secrets for credentials, and a Docker Config for the application configuration. Portainer is convenient but not required.

### 1. Create credentials

In your Swarm environment, navigate to **Secrets → Add secret** in Portainer. Create the following four secrets using your real account credentials. Enable the encode option when entering plaintext if presented by your Portainer version.

| Swarm secret name | Value | Container filename |
| --- | --- | --- |
| `cgm_dexcom_username` | Dexcom username | `/run/secrets/dexcom_username` |
| `cgm_dexcom_password` | Dexcom password | `/run/secrets/dexcom_password` |
| `cgm_skylight_email` | Skylight account email | `/run/secrets/skylight_email` |
| `cgm_skylight_password` | Skylight password | `/run/secrets/skylight_password` |

Do not enter credentials in the stack YAML or environment variables. The mounted secret filenames must match the application's expectations.

### 2. Create the Docker Config

In Portainer, navigate to **Configs → Add config**, name it `cgm_config_v1`, and paste your validated `config.json` contents. Docker Configs are not intended for secrets.

### 3. Make the image available

Build or load the same image on every eligible worker node, or publish it to a registry accessible by those nodes and adjust the stack image reference. Swarm does not distribute locally built images automatically. All eligible nodes must support the image architecture.

For a local build, copy an image between compatible workers if needed:

```bash
docker save skylight-cgm-bridge:0.1.0 | ssh USER@OTHER_WORKER 'docker load'
```

### 4. Deploy the stack

Create a Portainer stack named `skylight-cgm` using the following example. The worker constraint assumes a Swarm with eligible worker nodes; adjust it to suit your environment. Alternatively, save the YAML as `stack.yml` and deploy it from a Swarm manager with `docker stack deploy --resolve-image never -c stack.yml skylight-cgm` when using a local image.

```yaml
version: "3.8"

services:
  bridge:
    image: skylight-cgm-bridge:0.1.0
    user: "10001:10001"
    read_only: true

    # Optional: specify reachable DNS servers if Swarm DNS fails.
    # dns:
    #   - YOUR_PRIMARY_DNS_IP
    #   - YOUR_SECONDARY_DNS_IP

    environment:
      CGM_CREDENTIAL_MODE: secrets
      CGM_SECRETS_DIR: /run/secrets
      CGM_LOG_LEVEL: INFO
      CGM_HEALTH_FILE: /tmp/skylight-cgm-bridge-health.json
      CGM_HEALTH_MAX_AGE_SECONDS: "300"

    volumes:
      - type: tmpfs
        target: /tmp
        tmpfs:
          size: 16777216

    secrets:
      - source: cgm_dexcom_username
        target: dexcom_username
        uid: "10001"
        gid: "10001"
        mode: 0400
      - source: cgm_dexcom_password
        target: dexcom_password
        uid: "10001"
        gid: "10001"
        mode: 0400
      - source: cgm_skylight_email
        target: skylight_email
        uid: "10001"
        gid: "10001"
        mode: 0400
      - source: cgm_skylight_password
        target: skylight_password
        uid: "10001"
        gid: "10001"
        mode: 0400

    configs:
      - source: cgm_config_v1
        target: /app/config.json
        uid: "10001"
        gid: "10001"
        mode: 0400

    stop_signal: SIGTERM
    stop_grace_period: 120s

    healthcheck:
      test: ["CMD", "python", "healthcheck.py"]
      interval: 60s
      timeout: 5s
      start_period: 120s
      retries: 3

    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"

    deploy:
      mode: replicated
      replicas: 1
      placement:
        constraints:
          - node.role == worker
      restart_policy:
        condition: any
        delay: 30s
      update_config:
        parallelism: 1
        order: stop-first
        failure_action: rollback
      rollback_config:
        parallelism: 1
        order: stop-first
      resources:
        limits:
          cpus: "0.50"
          memory: 256M
        reservations:
          cpus: "0.05"
          memory: 64M

secrets:
  cgm_dexcom_username:
    external: true
  cgm_dexcom_password:
    external: true
  cgm_skylight_email:
    external: true
  cgm_skylight_password:
    external: true

configs:
  cgm_config_v1:
    external: true
```

The resource limits are starting values; adjust after observing your workload. The JSON configuration's time zone is authoritative for the bridge.

### 5. Verify deployment

From a manager:

```bash
docker service ls --filter name=skylight-cgm
docker service ps skylight-cgm_bridge
docker service logs -f --tail 30 skylight-cgm_bridge
```

On the worker currently running the task:

```bash
CGM_CONTAINER=$(docker ps -q \
  --filter label=com.docker.swarm.service.name=skylight-cgm_bridge)
docker exec "$CGM_CONTAINER" python healthcheck.py
docker exec "$CGM_CONTAINER" cat /tmp/skylight-cgm-bridge-health.json
docker stats --no-stream "$CGM_CONTAINER"
```

Verify both API statuses and check the physical Skylight for a current reading and timestamp. A successful heartbeat or calendar update alone does not guarantee current glucose data.

### Worker portability and recovery

The bridge stores no required state on a worker's local filesystem. Its secrets and configuration follow the task; calendar state is rediscovered from Skylight. Temporary heartbeat data, sessions, retry state, and local logs do not follow the task.

Keep `replicas: 1` and `order: stop-first`. To restrict eligible nodes more precisely, label them and use a `node.labels.cgm_bridge == true` placement constraint. A controlled migration between eligible nodes can be tested by removing the label from the active worker and restoring it after the replacement task has started on the other worker. Do not perform this test using only a role constraint, because the label would not affect scheduling.

Worker failover requires an operational Swarm manager/quorum, compatible images, and working network access. A network partition may still leave overlapping instances running; the bridge has no distributed lock. This is not medical-grade high availability.

### Credential and configuration rotation

Swarm secrets and configs are immutable. Create a replacement with a versioned name (for example, `cgm_dexcom_password_v2` or `cgm_config_v2`). Update the stack's external resource declaration and service source reference, preserving the target filename and ownership. Redeploy and verify the replacement task authenticates successfully. Keep the old resource until rollback is no longer needed, then remove it if unused.

No application code changes or image rebuild are required for credential or configuration rotation alone.

## Runtime settings

| Environment variable | Value / default | Purpose |
| --- | --- | --- |
| `CGM_CREDENTIAL_MODE` | Interactive locally; `secrets` in image | Select credential entry mechanism. Secrets mode does not fall back to prompts. |
| `CGM_SECRETS_DIR` | `/run/secrets` | Location of the four credential files. |
| `CGM_LOG_LEVEL` | `INFO` | Application log verbosity. Use `DEBUG` only for troubleshooting and review logs before sharing. |
| `CGM_HEALTH_FILE` | System temporary directory; `/tmp/skylight-cgm-bridge-health.json` in image | Heartbeat and service status file. |
| `CGM_HEALTH_MAX_AGE_SECONDS` | `300` | Maximum heartbeat age for liveness checks. |

## Display behavior and monitoring

Illustrative event titles:

| Condition | Display example |
| --- | --- |
| Reading available | `BG 125 mg/dL → \| 12:00 PM` |
| Previous-day reading at rollover | `BG: Waiting for today's reading` |
| Stale reading detected | `BG: STALE - Check Dexcom` |
| Reading unavailable | `BG: Data unavailable` |
| Graceful shutdown (best effort) | `BG: Bridge stopped` |

Status updates require access to Skylight. If Skylight is offline, DNS fails, the process is hung, or the host is abruptly stopped, the last displayed title can remain visible. Always check the sensor timestamp. The bridge cannot guarantee a stale-status update during an outage.

The health check measures the age of the application's polling heartbeat, not glucose freshness. API errors can be recorded while the polling loop remains healthy. The heartbeat contains operational timestamps and service status, not glucose values or credentials.

The application is designed to avoid logging glucose values and credentials. Logs can include event identifiers and operational metadata; review and redact logs before sharing.

## Troubleshooting

| Symptom | Suggested check |
| --- | --- |
| Credentials missing | Verify all four external secrets, container target filenames, UID/GID and read permissions. Do not print secret contents. |
| Configuration error | Validate JSON, replace placeholders, check the time zone and IDs, and confirm the management date is valid. |
| Dexcom authentication fails | Verify Share is enabled, account credentials are for the glucose owner, and the region is correct. Avoid rapid retries. |
| `ClientConnectorDNSError` / `socket.gaierror` | Compare DNS on the host, a standalone container, and the actual Swarm task. |
| `ReconnectCooldownError` | A previous failure triggered the retry cooldown; investigate the preceding error. |
| Old `Bridge stopped` messages in service logs | Swarm aggregates task logs. Check task IDs and timestamps; inspect only the current task if needed. |
| Image not found after migration | Build/load the image on the target worker or configure registry access. |
| Duplicate managed events | Stop the bridge and inspect ownership and target settings; resolve the duplicate safely before restarting. Do not delete unrelated events. |
| Healthy container but old glucose | Check both API statuses and the reading timestamp; heartbeat health is not medical monitoring. |

### Swarm DNS troubleshooting example

```bash
# Run on the host currently running the bridge.
docker exec "$CGM_CONTAINER" getent ahostsv4 app.ourskylight.com
docker exec "$CGM_CONTAINER" getent ahostsv4 share2.dexcom.com
```

The Dexcom hostname shown is for the US region. If default DNS works on the host and in standalone containers but not in the Swarm task, try the service-level `dns` option with DNS servers reachable from every eligible worker. This resolved a deployment issue during development without changing the application image or restarting the Docker daemon. It is not a universal requirement. Investigate routing and upstream DNS if the problem persists.

## Development and testing

Run the isolated automated tests from the project root:

```bash
python -m unittest discover -s tests/unit -v
```

The unit suite uses mocked API interactions. Live integration tests under `tests/integration/` may require real credentials and may create, modify, or delete test calendar events. Do not run them indiscriminately against a production calendar. Some earlier integration scripts may need updating for the current configuration structure before use.

The major application modules are:

| Module | Responsibility |
| --- | --- |
| `main.py` | Application lifecycle and polling loop |
| `api_clients.py` | Provider clients and retry policy |
| `calendar_manager.py` | Event discovery, lifecycle, ownership and cleanup |
| `glucose_provider.py` | Glucose reading and display logic |
| `config_loader.py` | Configuration loading and validation |
| `credentials.py` | Interactive and secrets-based credential loading |
| `observability.py` | Logging and heartbeat status |
| `healthcheck.py` | Heartbeat liveness check |
| `shutdown.py` | Signal handling and interruptible waits |

## Limitations and release status

- The provider integrations rely on third-party libraries and unofficial API access that can change without notice.
- This initial implementation is for a single managed glucose display. Multiple concurrent instances, multiple users, and additional glucose providers are outside the validated scope.
- A stalled synchronous Dexcom request may not be interruptible by the application; Docker can eventually terminate the process. Shutdown display updates are best effort.
- Docker Swarm startup, configuration/secrets loading, Skylight event recovery and graceful task replacement have been demonstrated. Full worker migration, sustained live glucose/health verification, and the first unattended midnight rollover are still to be confirmed before the initial release.
- The public repository security review and v0.1.0 release are pending. Do not publish personal configuration, credentials, identifying test data, or sensitive Git history.

## Community and Contributions

Questions, feedback, feature ideas and contributions are welcome!

Visit our [GitHub Discussions](https://github.com/Breeze773/skylight-cgm-bridge/discussions)
to get involved.

## Acknowledgments

This project builds on:

- [pydexcom](https://github.com/gagebenne/pydexcom) — Python access to Dexcom Share.
- [pyskylight](https://github.com/dknowles2/pyskylight) — Python access to Skylight's API.
- [Docker Swarm](https://docs.docker.com/engine/swarm/) and [Portainer](https://docs.portainer.io/) — deployment and management tools.

This is an independent personal project and is not affiliated with, sponsored by, or endorsed by Dexcom or Skylight.
