# Debian and Ubuntu installers

## Switch managed staging to PHP-FPM

For an existing Debian staging installation, use a verified checkout of this installer release. Keep a second terminal available. The switch briefly recreates the website, private publisher and cache. It leaves the host nginx virtual host, PostgreSQL, API, legacy website and timer deadlines unchanged. Do not start a new development window.

```bash
sha256sum --strict -c SHA256SUMS &&
sudo /usr/bin/python3 -I site.py --migrate-fpm &&
sudo /usr/bin/python3 -I archive_health.py
```

The pinned web baseline is [f01bcac289](https://github.com/AngeliqueDawnbringer/dawnbringer.net/commit/f01bcac289bb8c4f6815af16aace20814d292aa3). The cache talks to PHP-FPM through a private socket. The publisher keeps its own loopback nginx listener and separate socket. An existing image patcher is upgraded with a checksum-pinned copy. The development updater keeps its existing deadline.

A pending patch, unknown updater, concurrent update, divergent release, insufficient space or failing initial page check stops migration before activation. If the lock is busy, wait for the other update to finish and retry. Never bypass these guards. On failed activation the installer restores previous images and markers and rechecks the old services. The printed root-only backup directory contains image IDs and previous management files. Keep it until the release is accepted. If rollback itself fails, stop and inspect before attempting any further change.

After migration, check that the website, cache and publisher show healthy in `sudo docker ps`, the publisher rejects unauthenticated requests, and archive probes return 200. Review the sanitized diagnostic counters if 503s recur. Existing Apache hosts remain on the old patch path until explicitly migrated.

## Enable the saved Dawnbringer Service Map observations

After the exact API release `ffa4ebd6a26b6e6b2a83f68ff0978d02b69c49f9db7855135bb8eaaf2c8ea21b` is active, run the fixed-scope helper from the same verified installer checkout:

```bash
sha256sum --strict -c SHA256SUMS &&
sudo /usr/bin/python3 -I site.py --enable-service-map
```

The helper only extends the existing administrator approval for `dawnbringer.net` with passive address, nameserver, TLSA, registrar, expiry and DNSSEC observations. It preserves the approval token and mode, runs the existing observer once, and reads all six saved fields back through the public report API. Before any observation it requires the exact reviewed API commit, matching local and public source IDs, and one identical running image ID and managed tag across public, broker and observer (the revision tag, `dev-blue`, `dev-green` or `patch-current`). It rejects mixed colours, stopped containers and drift between the running image and its tag. It records that proof for `--agent-status`, acquires the API deployment locks and refuses a missing managed installation, pending patch recovery, untested API revision or closed development window. Re-running it is safe and idempotent. It does not change host packages, nginx, Docker, PostgreSQL versions, unrelated domains, timers or the development deadline.


Only launchers live here. Review the scripts before running them. Use a trusted private repository with a protected main branch. Its code runs with installation privileges.

## Debian host inventory

Before installing, review preflight.sh and verify its checksum. Run `sudo bash preflight.sh`. The script reports Docker storage, Swarm state and manager services, checks LVM, lists package candidates and simulates installing docker-compose without installing it. Redirected output also captures command errors and the nginx version. The report stays in your terminal and may include private infrastructure names. Review and redact it before sharing. Exit 1 indicates an incomplete check or an ID conflict. Exit 2 requires root. Always review port usage, capacity and existing services manually.

## Debian API on an existing Docker and nginx host

Download install-api.sh. Run `sudo bash install-api.sh --check` to see nginx hostname matches and Docker prerequisites. Run `sudo bash install-api.sh --prepare` to create a dedicated deploy key, fetch the private repository and prepare the local services. Grant read-only access after verifying the fingerprint. This does not publish ports or edit nginx sites. Read debian/README.md in the private repository for activation. The older run-installer.sh api role is for a separate native Ubuntu installation.

## First worker

Download install-worker.sh from this repository and run `sudo bash install-worker.sh --bootstrap`. Enter the private GitHub owner/name when prompted. Add the displayed SSH public key as a read-only deploy key after verifying the fingerprint on the host. Keep the terminal open while GitHub access is pending.

The worker sends its short hostname, public key and signed registration event to the public registration relay by default, even if DNS TXT discovery fails. Append `--no-notify` to skip this. The terminal and /var/log/dawn-worker-bootstrap.log show the public key when approval is needed. The private key stays on the host.

After approval the worker installs in standby. A certificate and reachable broker are needed to go online. Use `sudo bash install-worker.sh --status` to check it.

## Other roles

Run `bash run-installer.sh OWNER/REPO ROLE [arguments...]` as a regular user with Git, SSH access and a verified GitHub host key in known_hosts. Use the site repository for website and the API repository for the remaining roles.

- website, api, broker, observer, notify and verify use sudo.
- create-worker-ca, sign-worker, revoke-worker and refresh-crl run as the calling user on the CA host.

Arguments follow the private installer documentation. Pass file paths for sensitive inputs. Never put tokens, private keys, webhook URLs or configuration files in this repository. The temporary checkout is removed on exit.

## Dedicated worker host maintenance

The worker bootstrap enables daily Ubuntu security updates and weekly package upgrades across configured repositories, including Docker. Services can restart. It schedules required reboots at 04:00 UTC and checks worker health after boot. It may add 1 GiB of swap on small hosts. Weekly Docker rebuilds retain the previous image. Failures are logged locally and sent as signed events to the registration relay unless --no-notify is used. Existing workers need one rerun of the latest bootstrap, which recreates the container.

Workers also support temporary accelerated checks via an optional expiring DNS hint. See the private worker documentation for record syntax.

## Optional signed management releases

Bootstrap once and verify your administrator's dedicated Ed25519 public signing key fingerprint. Then run `sudo bash install-worker.sh --trust-release-key ./dawn-release.pub`. Only transfer the public key. This replaces the existing trust pin. The manager remains inactive without a pin. It checks hourly and during accelerated DNS checks. Signed management releases can change host services and run as root. The independent recovery component and trust pin are maintained manually. Application code still follows private main separately. See the private worker README for signing and recovery.

## Existing Debian broker update

On a managed d8a9da7 API host use sudo bash broker.sh to stage the pinned broker release and switch the controller. It builds a matching image for future operations. It leaves running containers, databases, CA material and nginx sites in place. It saves the previous controller path and template backup location. Before activating the new hostname, rollback consists of restoring those two templates, switching /opt/dawn-api/current back to the printed previous release and checking nginx -t. Do not remove any already active legacy mTLS site before its workers move.

Run sudo /usr/local/sbin/dawn-api broker check and confirm broker.dawnbringer.net points to this host before enabling HTTPS. Use DNS only initially. For Cloudflare rollout, preserve mTLS through TCP passthrough or separately implement and validate trusted edge authentication. See the private Debian README for activation, renewal and verification.

## Public staging on the existing Debian host

Run sudo /usr/bin/python3 -I new.py from the verified installer directory. This is a first-install bootstrap for new.dawnbringer.net. The script pins website revision 922e1067474c0e9a7ca153755293b38cade5f82d and requires an independent read-only website deploy key. It uses the existing host nginx, a new dawn-web Compose project, loopback port 18081 and private PostgreSQL storage. DNS must already point to the server. Confirm inbound 80 and 443 work for all published address families. Supply an email intended for public display. Only the initial website settings, bundled images and cookie article are initialized. Legacy articles and the optional report backend are separate.

Enter PUBLIC to publish without a visitor password. Search robots receive noindex. If a dedicated certificate is missing, the script asks for ACME contact and terms acceptance before using Certbot webroot. Check renewal with sudo certbot renew --cert-name new.dawnbringer.net --dry-run. Existing unmanaged sites are left in place. A failed activation restores the prior staging file. To withdraw staging, move only the managed zz-dawn-new.conf outside sites-enabled, test nginx and reload. This also removes the HTTP-01 renewal route. Keep /opt/dawn-web and /var/lib/dawn-web private and back up the website database separately.

Run python3 test_new.py to check guardrails and simulated rollback without Docker or nginx.

## Update the managed staging website

After the first installation, run `sudo /usr/bin/python3 -I site.py` from the verified installer directory. The updater uses the existing deploy key and imports 131 published editions from the private website checkout. It imports 45 illustrations through the media publisher. Existing article IDs are preserved except for first revisions matching the original archive body with missing illustration markers. Those receive a new version referencing the restored images. It keeps the configured email and only expands the unedited starter profile. A private PostgreSQL dump is stored under /var/lib/dawn-web. The first run of this release briefly replaces the website and publisher and starts an isolated nginx cache on the same loopback port. The AMP homepage and archive load public article cards from same-origin JSON feeds. Publishing changes invalidates the cache. Local checks include cache hits on the homepage and latest feed. Repeating the same release checks content in place. Failed activation attempts to restore the previous containers and retains imported rows. Host nginx, API, broker and legacy sites stay in place. This is a manual update with a brief interruption. It does not install an automatic updater.

## Temporary development mode

Verify site.py against SHA256SUMS. On the existing managed Debian website and API host run `sudo /usr/bin/python3 -I site.py --dev server`. On the Ubuntu worker use `sudo /usr/bin/python3 -I site.py --dev worker`. Each host starts its own 96-hour window with immediate checks and two minutes between completed polls. Do not rerun these commands during an existing window. Use `sudo /usr/bin/python3 -I /opt/dawn-dev/dev.py --stop` locally to end it early. Existing deployments can finish. At expiry no new development deployments start. The next tick disables the temporary timers. Worker maintenance and its ordinary hourly updates continue.

Promote tested commits by fast-forwarding the private staging branch in each repository after checks succeed. The host trusts that branch and does not query Actions. Promote compatible API changes before consumers. Check logs using `sudo journalctl -u 'dawn-dev@*' -n 50 --no-pager` and the existing dawn-worker-update.service on the worker.

The site may bootstrap the pinned cache release once. Subsequent polls build application changes with the pinned Dockerfile. The API updates basic.py, broker.py, pgstore.py and observe.py in public, broker and observer containers. The worker uses its installed updater for observe.py and worker/client.py with a temporary branch override. Host scripts, schema, credentials, signing services, nginx configuration and other infrastructure require separate review. This does not deploy database migrations or implement blue-green switching. Brief interruptions are possible. Failed website and API activation attempts restore prior images and hold that revision. Review the journal and promote a corrected commit. Monitor disk space during frequent builds. No global pruning is performed.

Run `python3 test_staging.py` for simulated rollout, rollback and expiry checks.

## Local deployment evidence

Run verified `python3 -I monitor.py --watch` with sudo on either machine. This reads local Docker and systemd state every 15 seconds. It prints no container environment, application logs, keys or tokens. Recorded release, image ID, start time and health are distinct. A missing health check is not a passing check. The full check also compares 23 selected public PHP and template files in the running staging website container with the Git blobs at the recorded revision. A match covers those files only. A changed container or missing file yields UNKNOWN. Press Ctrl+C to exit. Nothing is installed by this monitor.

## Publishing assistant

The intended approval portal is publish.dawnbringer.net. The draft assistant is an offline component only. Feed the JSON from the existing private publisher's GET for one live article to `python3 -I drafts.py` via standard input. It proposes an extractive summary when one is missing and marks illustration or layout review tasks. Keep the output private. It contains editorial suggestions and a revision fingerprint, never an executable publication request. It cannot publish, withdraw or connect to a database. Use the [private reviewer](EDITOR.md) for a single staging article. It ties each human approval to a preview and the current edition. Keep the publisher token and all write routes off the public site.

## Daily Dawn application image refresh

Use patch.py from this repository on the managed installation only. The site.py development timer cannot install host services. This separate timer does not fetch application source or extend development mode. It rebuilds from the existing PHP 8.4 Apache Bookworm, nginx 1.28 Alpine, Debian Trixie and Python 3.12 slim image lines. It refreshes container OS packages as well as security fixes. Upstream updates must exist on those lines. A distribution series change, runtime series change or runtime downgrade stops the rollout.

Use a private, trusted checkout on each host at the exact reviewed commit with successful CI. Keep `site.py`, `patch.py`, `monitor.py` and `SHA256SUMS` together. From the repository root verify the complete checkout before running anything as root.

```bash
sha256sum --strict -c SHA256SUMS
```

For an existing timer use the **Existing hosts with the release agent** instructions below. Only for a first installation on a managed application host with no existing Dawn patcher, run the matching command after successful verification.

- Debian with staging and API uses `sudo /usr/bin/python3 -I patch.py install server`.
- Ubuntu with an enrolled worker uses `sudo /usr/bin/python3 -I patch.py install worker`.

Installation checks current health and capacity, builds and tests candidates without switching the running applications, and only then enables dawn-patch@server.timer or dawn-patch@worker.timer. The daily trigger is 06:20 UTC plus up to 15 minutes. A missed trigger can catch up at startup. Use check instead of install for build-only validation. Both modes create local Docker build artifacts. Allow at least 4 GiB and 10% free on the Docker filesystem. The default local Docker builder, Compose and rootful Docker are required. No package or Docker Engine installation is performed.

The server covers website, publisher, cache, public, broker and observer. The worker covers mail. Identity issuance, intake, review, notification, PostgreSQL, legacy sites and host nginx remain outside this timer. Existing worker maintenance remains separate. Live services are recreated individually using Compose without dependencies. Allow short interruptions. This is not a blue-green switch.

With ROLE set to server or worker, use the installed copy.

```bash
sudo /usr/bin/python3 -I /opt/dawn-patch/patch.py status "$ROLE"
sudo journalctl -u "dawn-patch@$ROLE.service" -n 60 --no-pager
sudo systemctl start "dawn-patch@$ROLE.service"
sudo /usr/bin/python3 -I /opt/dawn-patch/patch.py disable "$ROLE"
```

The commands show status, show logs, request an immediate update and disable future checks respectively. Choose just the operation you need. Status includes available backup save and isolated verification unit results, not proof of off-host retention. Compare timestamps with the six-hour backup and weekly verification schedule. No live database restore is performed.

The installer compares application file hashes, package inventories and runtime versions, checks candidates without credentials or network, then verifies image IDs and health again after switching. The cache uses a dedicated tag to avoid retagging shared nginx images. Fixed source, runtime and tested tags are reused. Each managed runtime has at most two rollback tags, `previous` and `previous-alt`. Build cache and untagged layers still consume disk. No Docker-wide pruning is performed.

On failure the updater attempts to restore the prior group. Inspect /opt/dawn-patch/*.pending and service logs if rollback fails. The next run attempts recovery before another switch, holding if another deployment replaced the affected images. Do not remove pending records or previous images during recovery. Investigate lock contention and free space before retrying. Keep all backup, certificate and credential management procedures intact.

### Keeping the last successful rollback through another attempt

A completed patch receipt selects one rollback slot for its group. Existing receipts without the slot field select `previous`. The next changed candidate uses the other slot and checks the recorded image ID before touching the running services. A failed trial recovers the prior running images and leaves the completed receipt and its rollback slot intact. The patcher replaces that receipt only after the new images pass both health probes. These two slots protect a single operator rollback. They do not provide a general image history.

For an existing deployment, check the current monitor output and resolve pending recovery with the matching installed patcher before upgrading. Keep both tags and the journals. Use the reviewed and checksum-verified installer on each host independently as described below. Keep the approved `patch.py`, `monitor.py` and `site.py` from the same release together. The server refresh checks the installed patcher digest first. Installing the new patcher does not change the existing development deadline or install a new source poller. Do not downgrade the patcher while a receipt or pending operation uses an alternate slot. A source change after a patch may supersede that receipt. The image identity and configuration checks still apply.

### Reverting a completed runtime update

The automatic failure handler remains active. For a regression discovered after a successful switch, inspect status and the affected group's last record first. On the managed host run `sudo /usr/bin/python3 -I /opt/dawn-patch/patch.py rollback web`, replacing `web` with `api` or `worker` as appropriate. Only that group is touched. The command checks Compose configuration, previous image tags, disk capacity and current running image IDs. It refuses to overwrite a newer deployment or interrupt pending recovery. It requires a record created by this release or later. A failed undo attempts to recover the pre-command images. Check status and journal afterwards. A later scheduled patch can reapply the release. Investigate the regression before the next timer run.

### One-time MX activation on the API server

The installed development poller has no schema deployment step. Do not reinstall it or change the deadline. After verifying mx.sh against this release's SHA256SUMS, run `sudo bash mx.sh guarded` once on Debian. It verifies the active API revision, source ID, connected worker, database state, pending recovery, a local tagged API snapshot within eight hours and a restore verification log within eight days. These two records are independent. They cannot establish that the exact latest snapshot was restored. Missing evidence stops activation. The script runs only the pinned MX transaction, then checks the installed functions. Repeating it on an enabled database leaves it in place. It installs no timer and fetches no code. For rollback use `sudo bash mx.sh disable` with the same verified file. It retains the observation table and purge hooks. Running the original database bootstrap again can replace the wrappers. Verify with `sudo bash mx.sh check` after any database maintenance.

## Refresh an existing server without resetting the deadline

Use only on the Debian server during an active development window. Check the monitoring report first. Resolve any pending patch recovery before continuing. Install the matching patch.py above first if the independent timer is present. The site updater checks the installed patcher for compatibility. Neither command changes the worker updater.

In a new private directory run this block once using `REV` set to the complete commit SHA of a reviewed, successful installer main CI run. It checks the downloaded file and the previous updater version before atomically replacing only the polling executable. The two deadline checks must print the same value. The reviewed website supply-chain workflow at `.github/workflows/supply.yml` is permitted as CI metadata, not copied into the runtime build archive. Other workflow files, Compose, SQL and host changes are still outside the automatic website update scope. A metadata-only release does not recreate a container.

```bash
(
  set -eu
  umask 077
  test "${#REV}" = 64
  cd "$(mktemp -d)"
  base="https://raw.githubusercontent.com/AngeliqueDawnbringer/install-scripts/$REV"
  curl -qfsSLo site.py "$base/site.py"
  curl -qfsSLo SHA256SUMS "$base/SHA256SUMS"
  grep -E '^[0-9a-f]{64}  site[.]py$' SHA256SUMS >site.sha256
  test "$(wc -l <site.sha256)" = 1
  sha256sum --strict -c site.sha256
  sudo date -u -d "@$(sudo cat /opt/dawn-dev/until)"
  sudo /usr/bin/python3 -I site.py --refresh-server
  sudo date -u -d "@$(sudo cat /opt/dawn-dev/until)"
  sudo sha256sum /opt/dawn-dev/dev.py
)
```

Future application deployments alternate dev-blue and dev-green API tags and check image IDs on switch and rollback. This bounds new development tags. Services still restart individually. Existing SHA tags, stopped containers and Docker build cache remain untouched. Low disk space holds the next switch. A pending patch recovery blocks development for that group. Recheck service status and running images after the next change. The public status feed includes source_id, the first 20 hex characters of SHA-256 over the concatenated binary SHA-256 digests of basic.py, broker.py, observe.py and pgstore.py in that order. Compare that with the tested sources. It identifies public API code independently of the recorded Git revision and Docker image ID.

The temporary source poller builds on the verified currently running application image, not a freshly pulled upstream runtime. This retains the already installed PHP, Python and distribution package patches. Website builds replace the same application paths copied by the reviewed stack Dockerfile, including removing obsolete views. API builds update only the four supported source files and leave the other runtime files unchanged. Build network access is disabled. A candidate must preserve the previous image's filesystem layer prefix, user, environment, startup and existing health-check configuration before the normal isolated checks and switch. The daily patch timer independently rebuilds runtimes from the approved base series; source promotions do not replace its maintenance. Each source update adds at most one filesystem layer. The poller holds before building when the running image already has 90 layers; have the operator review a fresh tested runtime rebuild before more source releases. The patch timer may report unchanged when no package or source fingerprint changed, so do not assume it flattened the active image. Never globally prune Docker to resolve a layer-budget hold.

## Host checks and development handover

Use a private working directory on each host. The following monitor is read-only. It runs once unless you add `--watch`. Select `REV` from a reviewed, successful installer main CI run (the complete commit SHA). Fetch both the monitor and its checksum manifest from that immutable revision, rather than pairing a changing main branch with an older hard-coded hash.

```bash
(
  set -eu
  umask 077
  test "${#REV}" = 64
  cd "$(mktemp -d)"
  base="https://raw.githubusercontent.com/AngeliqueDawnbringer/install-scripts/$REV"
  curl -qfsSLo monitor.py "$base/monitor.py"
  curl -qfsSLo SHA256SUMS "$base/SHA256SUMS"
  grep -E '^[0-9a-f]{64}  monitor[.]py$' SHA256SUMS >monitor.sha256
  test "$(wc -l <monitor.sha256)" = 1
  sha256sum --strict -c monitor.sha256
  sudo /usr/bin/python3 -I monitor.py
)
```

On Debian, the full monitor check also reads the fixed Dawnbringer Service Map report through the local public API socket and through the normal cached public HTTPS URL. It reports the activation receipt separately from both current report projections, including observation age and the number of six expected fields published. A field marked unknown is inconclusive rather than absent. Missing fields are named; DNS record values are not printed. These are passive saved-report reads, not new worker jobs, container health checks or automated recovery actions. A local/public difference may be the HTTP cache; compare report dates before investigating. The activation receipt alone does not establish that the current report is populated.

The rollback inventory checks the managed Compose path and file digest against the last successful patch before comparing image IDs. It holds a mixed API inventory or pending worker recovery. Missing evidence or a changed deployment needs operator review. Matching IDs and configuration alone cannot establish service health.

For a short screenshot of installed updater versions, use the same verified monitor and select one command on the corresponding machine.

- Debian server — `sudo /usr/bin/python3 -I monitor.py --updaters server`
- Mail worker — `sudo /usr/bin/python3 -I monitor.py --updaters worker`

This mode reads local files only. It prints full SHA-256 fingerprints of the application patcher and either the temporary server poller or the worker updater and its original backup. MATCH means the file matches the reviewed pin. ORIGINAL means the worker still has the earlier updater. DIFFERENT needs review. UNKNOWN includes missing files and unexpected ownership or permissions. The command exits with status 2 unless all selected files match. Keep the report private. This check is separate from the running container, daily patch result, pending recovery and timer checks in the full report.

The Temporary agent line reports the release-window opt-in separately from the executable checksum. A match does not prove a poll succeeded or that migrations ran. Hold any upgrade if the deadline exceeds the original cutoff, the marker differs from the deadline or file ownership cannot be verified. Do not rearm the window for diagnosis.

The full server monitor also reads the saved Dawnbringer history over the local API socket. Compare the receipt with the returned data. Snapshot fallback means the API returned no extended samples. A receipt alone cannot establish that the database contains a full month of observations. Unknown or truncated results require review. The monitor prints counts only.

To compare with tested commits, append the following optional arguments to the verified monitor command in the private directory. Use the complete site SHA (40 lowercase hex digits) and API SHA (64). Workers accept a full 40 or 64 digit SHA for compatibility with both repository formats. Choose the approved worker revision separately if it differs from the API.

- Debian server — `sudo /usr/bin/python3 -I monitor.py --expect-site "$SITE_SHA" --expect-api "$API_SHA"`
- Worker — `sudo /usr/bin/python3 -I monitor.py --expect-worker "$WORKER_SHA"`

A single run exits with status 2 if any requested marker is unreadable, invalid or different. Watch mode keeps reporting without writing. A match only confirms the recorded revision. Check selected file comparisons, image IDs, heartbeat, health and pending recovery independently. Other readiness warnings do not change this exit code.

Record a snapshot before and after the development deadline on both machines. Watch mode refreshes release and container state every 15 seconds and the more expensive readiness checks every 15 minutes. Unavailable evidence is marked UNKNOWN. Keep the report private.

- During development, check each temporary poll separately. The monitor flags an idle poll older than five minutes against the two-minute poll interval. A running poll may still be building. A completed poll can still have a held release. After expiry investigate any service still running and check that its timer has stopped. A missing deadline alone does not confirm shutdown.
- Compare the staging SHA, recorded release and running image IDs independently. Inspect failed service results, held releases, patch journals and the most recent successful health checks. Use the role-specific patch status command above if installed.
- Check free space on the Docker and backup filesystems, including the default restore staging area at `/var/cache/dawn-backup`. The monitor flags fewer than 5% available inodes even if plenty of bytes remain. Verify any custom work directory separately. Review the API inventory above five revision tags. This is a warning threshold. Older development updaters leave revision tags. The current version alternates two API tags. Keep all active, stopped-container, pending, recovery and known-good images. The monitor never deletes images or build cache. Do not globally prune the shared host.
- The monitor looks for standard local Restic snapshots tagged by role, plus the corresponding isolated restore success message from the verification service. Eight hours for snapshots and eight days for restore checks allow for the six-hour and weekly schedules. Confirm the latest unit results too. Custom repositories require independent evidence. Missing logs, local-only snapshots or a recent save alone cannot establish recoverability. Verify off-host custody separately. Never test a restore against a running database.
- Each web and API backup review checks the last snapshot and isolated restore log separately against the standard save and verify services and timers. A failed, disabled, missing or running check requires review even with recent timestamps. The restore log does not identify a specific snapshot. Never infer that the latest backup was tested from its age alone.
- Check default certificate files and investigate expiry warnings under 14 days. Confirm custom certificate paths and what TLS actually serves separately. No DNS or certificate changes are made.
- Confirm the temporary timers stop after their next expired tick. Verify worker update and enrollment services, existing maintenance and the independent patch timers. Record any unverified hosts, failed updates, outstanding recovery and the last working revisions before handing over. Do not rerun development installation to check status.

### Archive availability diagnosis (Debian only)

If the public verifier reports intermittent HTTP 502 or 503, collect the time and failing route. From a trusted checkout of a tested installer revision, verify `SHA256SUMS` and run `sudo /usr/bin/python3 -I archive_health.py` once. The helper samples the exact staging website and cache containers by Compose labels, counts predefined failure types in at most 500 Docker log lines per service from the preceding hour, and makes four local HTTP GETs via the staging cache on port 18081. It prints only fixed route names, timing, HTTP status, allowlisted cache state, restart count, last OOM flag and aggregate failure counts. It never outputs raw log lines, response bodies, request headers, tokens or container environments.

HTTP 200 alone does not establish a healthy archive. The archive HTML must include its heading, show-all source and closing tag. A published feed must be a readable JSON envelope with no duplicate keys or nonfinite values, nonempty distinct numeric article links, and a count consistent with its own response. The latest feed has at most five primary cards and four additional cards, with a matching `more` flag; the first archive page has up to 50 cards and show-all has the reported full count. Run the independent public verifier to compare ordering and membership across pages. Do not equate separate requests with one immutable publication snapshot.

The helper also reads up to 32 site deployment events from the past hour. Compare UTC times and full revisions with the failing request and the active website marker. A build start and successful checks bound the deployment interval. They do not prove an outage occurred during replacement. A rollback request requires an independent check of the running version. Missing journal entries leave the timing unknown. Raw journal messages stay private.

Compare loopback results with the separately observed public staging response. An application-format 503 or database exception suggests a website runtime or data-connection issue. Upstream connection or timeout counts suggest a proxy-to-website issue. If loopback works but the public endpoint fails, investigate the existing public proxy path separately. Cache BYPASS is expected for an unsupported or filtered query and is not proof of the cause of a 503. A successful sample does not close an intermittent incident. No previous errors may remain in the sampled logs after a container replacement or log rotation. Missing evidence is reported as UNKNOWN or null. Exit status 2 means at least one route failed the bounded check. Keep the report private. This helper does not alter host nginx, services, timers or databases.

## Enabling automatic runtime checks and the approved MX change

Use the verified site.py from this release. On Debian during the existing development window run `sudo /usr/bin/python3 -I site.py --setup server`. On the worker run `sudo /usr/bin/python3 -I site.py --setup worker`. Both download the pinned patch installer, verify its digest and test builds before enabling the separate daily timer. The server then refreshes its current polling executable and queues MX. If the second step fails, the daily timer may already be active. No development timer or deadline is created or extended. The daily timer continues after expiry. Worker enrollment and maintenance are unchanged.

For MX alone on Debian use `sudo /usr/bin/python3 -I site.py --queue-mx`. This replaces the managed polling executable only if its version and patch compatibility are recognized. It approves exactly one digest-pinned migration helper for this window. It runs after a successful API poll even if the application revision is unchanged. The helper also verifies the SQL digest. Failure leaves the request pending with a thirty-minute retry interval. Missing backup evidence or a different API source holds activation. Inspect `sudo journalctl -u dawn-dev@api.service -n 40 --no-pager` and `sudo ls -l /opt/dawn-dev/mx.*`. Completion moves mx.request to mx.completed. No future migration is implicitly authorized. To cancel pending retries remove only the mx.request marker while the service is idle. This does not undo a running transaction. For a completed migration use the verified mx.sh disable procedure above.

Check `sudo cat /opt/dawn-dev/until` before and after the operation. The values must match. Do not run --dev again. Check daily service status and health independently from application deployment.

### Existing Debian development window

Use the verified site.py from the tested installer revision with
`sudo /usr/bin/python3 -I site.py --upgrade-agent` on Debian only. Compare
`sudo cat /opt/dawn-dev/until` before and after. Keep the existing worker
updater and both daily patch timers. Never rerun --dev to refresh an agent.

The API poll consumes one local approval for SPF and DMARC storage. The
pinned API revision passed Actions run 51007993277 and the pinned helper
passed 51009851712. CI is checked when releasing the installer. The server
checks ancestry, unchanged runtime files, helper and SQL hashes, current
worker availability, disk headroom, a fresh local dump and an isolated
restore with forward and rollback rehearsals. No raw staging SQL or extra
migration is approved. A new migration requires a reviewed catalog update.
A failed switch disables the new lookup and exchange functions while
retaining observations. No live database restore. Inspect a held attempt
before any retry. The private local dump does not establish off-host recovery.

Use `sudo /usr/bin/python3 -I /opt/dawn-dev/dev.py --agent-status` and
`sudo journalctl -u dawn-dev@api.service -n 40 --no-pager`. At handover
record the active commits, original expiry, failed units, backup directory,
restore evidence and private review count. The previous executable is in
/opt/dawn-dev/dev.previous. To revert the agent only while the unit is idle,
verify the prior digest and atomically replace dev.py with a private copy
of dev.previous. This leaves schema and timer settings unchanged.

A private API staging revision can supply review/draft.json with exactly
id, expected (positive edition number), title, markdown and image_sha256
(null or SHA256 of review/cover.webp). At most 64 distinct proposals are
held under /opt/dawn-dev/review. Treat those files as untrusted. No rendering,
publication, credentials or publisher access. A reviewer still needs to
validate media and match the expected edition before import.

### Optional Dot review

On the managed staging server run the checksum-verified editor.py and drafts.py
from the same tested installer revision. Use
`sudo /usr/bin/python3 -I editor.py 1113 --dot` for a proposal on article
1113. Use an existing reviewer SSH connection and the printed tunnel command.
The private origin still requires its own access gateway. Never expose the
publisher or forward its credentials.

The dedicated dot-review branch of the private website repository contains
data only. Never merge it. Each review/ARTICLE_ID.json requires
id (integer), title (full current title), summary, rationale, cover and alt
(plain strings, no line breaks, maximum 2000 characters each, file limit
16384 bytes). Leave summary empty for an illustration-only idea.
When Dot suggests only a cover, an empty or whitespace-only summary makes
the entire review session read-only. You can compare editions and review
the proposed alternative text. Open a separate session without the proposal
to edit a summary or restore an edition. No artwork is uploaded.

An optional integer `expected` pins the source article edition from an
authenticated publisher read. Never infer it from the date, article ID or
cover version. The portal rejects mismatches before presenting the draft
and again on submission. Older proposals without an edition display a
warning. Duplicate fields or any other extra keys are rejected.
For shared initial covers, compare the live illustration with the media
edition before recommending changes. The website may use a file-backed
cover that differs from the original publisher image.
The reviewer fetches the branch with the existing read-only website key,
without checking it out. No deployment or development timer is involved.
The private editor checks the article and media through authenticated GETs
when the reviewer opens the session. A matching title does not guarantee
unchanged content. Compare with the current source, then preview edits.
Approval writes only the reviewed summary on a current edition. Artwork
and alt text remain suggestions. No automatic uploads or article writes.

### Evidence at handover

Use the verified one-shot monitor on each host. For each managed group it compares the running container image IDs with the most recent completed patch journal and checks the expected previous image tags. A later application deployment can supersede an otherwise successful patch. Matching IDs alone cannot authorize rollback. The patch command must still check the Compose configuration and service health. A pending journal takes precedence. Missing records are inconclusive. The policy marker records activation only and cannot certify a current backup or restore.

At window close, capture the active revisions, API source match, service failures, Docker versions, patch inventory, development image counts, free space and certificate dates. Record local snapshot and isolated restore freshness separately from off-host evidence. Retain the matching website release for file-backed covers. Do not remove images in use, previous tags, pending recovery materials or shared-host caches. Confirm temporary polling has stopped and the daily application patch timers remain enabled.

### Checking the end of temporary polling

Run the read-only monitor on the Debian server and worker again after the first expired polling cycle. The temporary poller removes its deadline file when it stops. A missing deadline alone cannot confirm shutdown. The monitor checks each detected development timer for both inactive and disabled states, and checks that systemd has unloaded the worker development override. A REVIEW or UNKNOWN requires local inspection. Leave the regular worker maintenance units in place.

The independent server and worker patch timers should each remain active and enabled on their respective host. Check the latest service result, image inventory and health separately. A timer can run even after a failed patch. No command in this check extends the development window.

### Evidence of daily application patching

The full monitor reads the last tested candidate for each application from the local patch service journal. It shows the base and runtime versions before and after the build. Only an exact full image ID match with the running service earns “matches running image”. The API requires public, broker and observer to agree. A candidate may have passed tests without being activated, including when a rebuild found no changes. A later development rollout may also replace it. Treat unconfirmed matches and missing logs as unknowns. Check service completion, health and rollback inventory separately. This check starts no containers and runs no commands inside them.

The public release verifier expects one initial request and two conditional reads per mail check in the overview markup. It rejects missing, duplicate and unexpected sources without triggering live lookups.

Run the read-only monitor separately on the Debian server and the worker. Compare the installed patcher fingerprint with the reviewed release. A mismatch merits inspection before any installer change. The monitor reads the most recent systemd service result and reports the time since completion on this boot. A successful check may find no new image. A running timer alone cannot establish that the last build passed. Investigate FAILED immediately and STALE after 30 hours. UNKNOWN includes reboots or missing unit properties. Check the journal for the matching service locally and inspect rollback inventory before attempting recovery.

The full Debian monitor also reports the exact SHA-256 of the installed temporary source poller and the immutable running API and website image layer counts. Review at 80 layers and hold source builds at 90; plan a tested scoped runtime refresh rather than pruning or discarding security patches. Missing or divergent images are UNKNOWN. The monitor never flattens or changes images.

The monitor flags a development deadline later than 26 December 2026 at 02:56:57 Stockholm time and respects earlier recorded cutoffs. It never writes the deadline. At handover confirm stopped development timers, removal of the worker override, and separate active patch timers. Record any unknown backup, isolated restore, certificate, image retention, health or disk evidence as an open item.

### Private review rehearsal for article 1108

Use the Debian staging host and a reviewer account. The commands below use the tested files in a checkout of this installer revision. Check the website has a current article 1108 and its matching proposal in the private dot-review branch. Start with the one-session SSH tunnel. The public website and its network configuration stay untouched.

```bash
(
  set -eu
  sha256sum -c - <<'SUMS'
cd6735cadf829c600e9e06b7e1933201d028847c364e50fa33af370341e4c58c  editor.py
d3ca385e6222845ff8b1f480595a4eac78bec0e4ecd73caa444602b63cb9be61  drafts.py
SUMS
  sudo /usr/bin/python3 -I editor.py 1108 --dot
)
```

Use the printed tunnel from your workstation. Before signing in, check that the local review page challenges for authentication. Keep the temporary password in the private terminal. Check the article ID, edition and current summary. Open a previous edition if available. Return to the current edition and preview the proposed difference without approving. Confirm the current edition number has not changed. Close the session with Ctrl+C and confirm the tunnel can no longer reach the review page. A conflict requires a new proposal or a fresh media review.

For publish.dawnbringer.net use --private-origin before --dot only behind an existing restricted TLS gateway. Require reviewer authentication at that gateway and forward only this session’s Unix socket with the original Host and Origin. Never route the publisher directly. Confirm unauthorised users cannot reach the review screen and an authorised reviewer still sees the session challenge. If those checks cannot be performed, retain the SSH-only workflow.

### Checking a promoted release independently

From a workstation with Python 3 and outbound HTTPS, run the checksum-verified `verify_release.py`. Use `python3 verify_release.py --saved-details --api-source 207db55d8c3797ad1df1` for the December 22 transport map build. For later builds substitute the expected source fingerprint derived from the tested basic.py, broker.py, observe.py and pgstore.py files. Never copy the expected value from the running endpoint.

Once the reviewed standards feature is deployed on both sides, add `--standards` to the command using the expected `--api-source`. This checks one fixed staging page and one saved JSON response for dawnbringer.net. It requires the versioned 16-check report, at least one observation, consistent totals and correctly scoped source links and times. An older API, an unavailable projection or a second data source fails verification. The checker never follows evidence links. An untested protocol is a valid outcome. This tests the delivery of evidence and does not measure TLS support or prove a service is reachable.

For offline browser rehearsal, use reviewed website, API and installer checkouts with Playwright, a local Chromium executable and the local AMP runtime files listed in the website’s `tests/amp_browser.py`. Include the rendered candidate HTML for `/tools/services/?domain=dawnbringer.net&report=standards` as `standards.html`. Run from the installer checkout.

```bash
python3 -I standards_browser.py --website ../dawnbringer.net --api ../dawnbringer-api --fixtures ./fixtures --chromium /path/to/chromium
```

The test intercepts all page requests, invokes the local API in memory against synthetic storage, and blocks broker and DNS calls. It checks that the verifier rejects incomplete responses, accepts the recovered report, and that keyboard refresh shows the new data at 320, 375 and 1280 pixels. This does not exercise a live PHP server, PostgreSQL, host networking or the deployed browser path.

With `--saved-details`, the checker also visits the five fixed saved-record pages and checks their data sources and live links without following those links.

The check downloads the staging HTML and archive JSON, verifies archive ranges, navigation and numeric IDs, then checks the API source, worker counts and saved map projections. It rejects redirects and never follows lookup links or submits jobs. An expired transport cache is valid. An offline worker, missing projection or revision mismatch needs investigation. Omit --api-source for website-only checks. Use a browser separately to confirm AMP rendering and actual interactions.

### Optional mail transport storage on the Debian API host

The Service Map also distinguishes a current null MX verdict from an absent MX record. Both use the existing short-lived queue result. After the optional migration, an expired negative answer appears as last known with its original UTC date. An accepted positive MX answer clears that negative even if it lacks individual mail servers. The map never submits a job. Live checks still use the one-minute cache.

The default poller deploys the reader. The opt-in history migration agent can install this schema as a prerequisite. The migration SQL stays pinned to API commit `97504bbe60a020722da585a369cb915c22dc331bb08e1ae43cba0ed96b9cc54a`, source `207db55d8c3797ad1df1`. It stores the latest confirmed MTA-STS, TLS-RPT and negative MX verdicts with domain, feature and time. The existing observer purge removes entries at 29 days and the map excludes entries at 30 days. Blocking removes matching data. Ordinary worker polls continue using the minute cache.

The transport helper accepts the original revision and source pair above or API commit `67e111401dfc41c0c58bfb3e42f4716dace7e64daabefb06810057b960f5a6e6` with source `f22685aae8bd6b37edb3`. Use the source fingerprint for the actual approved commit in the verification commands below. The helper rejects crossed pairs, unrecognised release markers, unavailable workers and a failed API deployment marker before enabling or upgrading storage. The existing migration checksums, isolated rehearsal and rollback steps apply to both releases.

Use the reviewed installer revision in a trusted directory. Verify the pinned checksums. Before activation review `sudo python3 -I monitor.py` on both hosts for failed units, backup and restore evidence, free space, certificate expiry, pending rollback and timer status. Hold for missing or stale backup evidence. Check that the normal API purge job is operating. On Debian only, run the following separately.

1. Run `sudo bash transport.sh check`. For `legacy`, follow the separate upgrade procedure below. Expect `ready` after the SPF and DMARC migration. Stop on any other state. Both `enabled` and `upgraded` already support negative MX. Leave them in place.
2. Run `sudo bash transport.sh rehearse`. Expect a private backup path and a successful isolated restore, forward migration and rollback. This uses the current database image without network access and makes no live schema change.
3. After successful rehearsal and review, `sudo bash transport.sh enable` repeats the backup and rehearsal, checks the original deadline, release, storage and health, then applies the additive migration in a transaction. The postflight checks broker access denial, worker availability, API identity and the read-only map. A failed postflight attempts to disable storage and leaves the observation rows subject to purge.
4. Repeat `sudo bash transport.sh check` and expect `enabled`. Run `python3 verify_release.py --api-source 207db55d8c3797ad1df1` from a workstation. Once ordinary traffic has supplied a confirmed verdict, check the Service Map again after a minute for a dated last-known result. A missing result before any observation is expected.
5. For a manual rollback from enabled state, run `sudo bash transport.sh disable` and verify `disabled`. This rehearses the change on an isolated copy and reverts reads to the live cache. A disabled installation requires review before any reactivation. Check status and the broker again. Preserve backup directories under the site's private backup retention policy.

Do not rearm development timers, apply this on the worker or restore a dump to the running database. If the active API revision differs, review and retest a new pin. Do not edit the checked values in place.


### Upgrade an earlier active transport installation

Use only the installer revision whose checksums you have verified. This is an operator step on Debian. The staging poller only fetches the migration files. All backup, health and release prerequisites from the preceding section apply. Leave a failed deployment or pending runtime rollback for review first.

1. From the trusted installer directory run `sha256sum --strict -c SHA256SUMS` and `sudo bash transport.sh check`. Proceed here only for `legacy`. The current release must match the pinned API commit above.
2. Run `sudo bash transport.sh rehearse-upgrade`. Confirm a fresh private backup, isolated restore, upgrade and rollback passed. Confirm `sudo bash transport.sh check` still reports `legacy`. No live database restore is involved.
3. After reviewing rehearsal output, `sudo bash transport.sh upgrade` repeats the rehearsal and rechecks the deadline, API and worker before a short transaction. Verify `sudo bash transport.sh check` reports `upgraded`, then run `python3 verify_release.py --api-source 207db55d8c3797ad1df1 --saved-details` on a workstation. This tests live public reads. Only later observations can establish whether negative answers persist.
4. A failed postflight attempts a rollback. For manual rollback from `upgraded` run `sudo bash transport.sh revert`. Expect `reverted`. The previous transport reader and trigger resume. Stored rows remain subject to purge and the wider checks remain so no data is deleted. This state requires review before any further upgrade. Never replay the original installer or try to restore over the running database.

For a separate website check run `python3 verify_release.py --experience` to verify both bookmarks, parent navigation and sitemap.

### Check homepage and detail views after deployment

Run `python3 verify_release.py --details --saved-details --covers --experience --api-source 207db55d8c3797ad1df1` from a workstation with Python 3.10 or later for this API runtime. Use the reviewed source fingerprint for any later runtime. This checks website HTML, cached feeds, the public fleet count and an existing report for Dawnbringer. It never follows document links, runs AMP or submits a live lookup.

The initial selector must already contain all five records for the selected domain. A live detail exposes one record, up to two follow-up reads and one report. A saved detail exposes only the existing Service Map. The optional cover check compares all nine homepage cards with the archive and catches duplicate cover references or mismatched thumbnails. Check the actual image responses separately. If a check fails during a switch, record the error and repeat the complete check after the switch. Hold further releases on persistent failures.

### Recovery before a patch switch

Before replacing the installed patcher, check the latest read-only monitor report. Resolve any pending patch with the matching installer first. Keep the original journal and rollback images. A changed Compose manifest, missing previous image, unexpected service or different deployment now holds recovery before any service is recreated. Investigate the drift before retrying. Do not edit or remove journals to force a switch. This update changes only the application patcher and can be installed with the server or worker command above. It does not require updating the development timer.


### Existing hosts with the release agent

Run these checks independently for each host. Use a private checkout at the reviewed main commit after all CI jobs pass. On Debian set `ROLE=server`. On the enrolled worker set `ROLE=worker`. Check the role, reviewed commit ID and checksums before granting privileges. Never run the combined setup command here because it also queues the separate MX task.

```bash
git rev-parse HEAD
sha256sum --strict -c SHA256SUMS &&
  sudo /usr/bin/python3 -I monitor.py --updaters "$ROLE"
```

Confirm available disk and rollback inventory. Resolve failed jobs and pending recovery first. This upgrade accepts only the reviewed single-slot patcher beginning `38953085ac68` or the already installed matching candidate. An old digest will show as different on the first report. The compact monitor also compares the separate development poller or worker script and can exit nonzero for those files. Review each line independently. Use the checksum-verified checkout’s `sudo /usr/bin/python3 -I patch.py status "$ROLE"` and full `sudo /usr/bin/python3 -I monitor.py` for operating evidence. The installer checks the full digest and requires an enabled, active patch timer and an idle patch service. Stop on any other mismatch.

```bash
sha256sum --strict -c SHA256SUMS &&
  sudo /usr/bin/python3 -I site.py --refresh-patcher "$ROLE" &&
  sudo /usr/bin/python3 -I monitor.py --updaters "$ROLE"
```

The candidate runs a build and health rehearsal before replacement. The installer rechecks the patch lock, pending journals, timer and old file, saves the previous executable at `/opt/dawn-patch/patch.before-slots` and atomically replaces only the patcher. Repeat runs with the matching executable skip the rehearsal. It does not enable timers, queue MX, change the development poller, switch images or restart services. Do not copy the backup into service while alternate-slot journals exist. Use the matching installed patcher for image rollback. After the first scheduled check confirm successful execution, the matching digest, application health and previous image IDs on each host. An installer update alone does not prove a successful image switch.

### Reuse staging connections

On a workstation with curl and Python 3.10 or later, run `python3 verify_release.py --pooled --details --saved-details --comparison --covers --experience --api-source 207db55d8c3797ad1df1` for the tested runtime. This uses one curl invocation for the selected fixed routes and one for the numbered archive pages. All URLs are fixed or generated from a bounded count. It does not follow redirects, retry errors or submit jobs. Each response is limited to 2 MB. Temporary files are removed on exit. A gateway reset still fails the check. Compare with the local status and service logs before drawing conclusions about the failing component.

For a one-off illustration audit after a cover release, run `python3 verify_release.py --pooled --images` on a workstation. This includes the cover reference check, downloads up to 200 distinct staging files in sequential batches and checks status, media type, WebP container headers, length and duplicate full-size content. It does not decode pixels or prove editorial relevance. Use the lighter `--covers` check for routine verification.


Use `--comparison` to check the link from the Service Map, the two-report template and the return link. This checks only fixed staging HTML. It fails if the page includes any worker lookup, a second data source or a report for another domain. The updated API allows one final read when an earlier cached observation is still refreshing. A read never schedules additional work. Verify the deployed source before running the optional transport rehearsal. No database changes are needed for the comparison or the refresh fix.

### Website checks before a development switch

After the one-time Debian refresh above, the website poll leaves the running image and revision alone for documentation or test changes. For runtime changes it checks the current and candidate PHP versions, Apache configuration, database driver and PHP syntax in disposable containers without network, credentials or mounted volumes. It refuses a PHP downgrade or series change. A failed candidate is held for inspection. Check the site service journal and the staging-failed marker before advancing a corrected revision.

The poll verifies the original website container is still running, tags the previous image for recovery, then verifies the immutable image ID after switching and after any automatic rollback. Website and API polls recheck the existing deadline before switching. The website still has a single origin. A brief interruption remains possible during replacement. This change adds no timers and requires no worker changes.

For the section link release, add `--article-links` to the pooled verifier. It reads two fixed staging articles, 14 and 1113, and checks their canonical URLs, archive covers, image preloads, sharing metadata and section targets. A renamed sample needs review. The verifier never follows article links or fetches URLs supplied by a feed.

For the saved SPF and DMARC release, add `--saved-policies` with `--api-source 207db55d8c3797ad1df1`. This checks the two templates against the existing Service Map response without starting any new checks. A missing observation is reported separately. An observation with a missing or malformed interpretation fails verification. This reader change needs no host refresh or migration.

### Worker source and broker activity

On the worker the full read-only monitor compares `/app/client.py` and `/app/observe.py` in the running Dawn mail container with the recorded revision in the existing local Git cache. It never fetches a revision. The check supports both of the worker updater's repository formats. Missing objects, more than one running mail container or a switch during inspection are reported as unknown.

The heartbeat is written after the worker accepts a broker response and validates its job list. A recent heartbeat can include an idle exchange. It does not confirm delivery of any particular result. At 60 seconds the monitor marks it stale. Compare the worker update service, enrollment and certificate status before considering a rollout. Run the monitor again if a release was in progress.

### Check the private publisher before review

From a trusted checkout verified against the selected successful CI revision, run `sudo /usr/bin/python3 -I monitor.py` on Debian. Look for `Private publisher` and `anonymous HTTP 401`. The monitor checks the staging origin and loopback configuration, one internal data network, no published publisher port, read-only writer and token mounts, and the absence of known publishing mounts on the website and cache. It sends one anonymous GET inside the publisher, discards the response body and checks for a container change. It never uses the publisher token. In watch mode this runs on full checks only.

Hold editorial access on REVIEW or UNKNOWN. Check the separate backup and restore evidence before approving any changes. These checks cover selected Docker settings and an anonymous response. They cannot verify a private gateway, SSH access policy, public DNS or a human review. Keep the editor behind the private SSH session described in [EDITOR.md](EDITOR.md).

### Check the browser-facing release

For the December 22 saved policy release, from a workstation with Python 3 and curl run the following command after verifying the checkout.

```bash
python3 verify_release.py --pooled --details --saved-details --comparison --article-links --recent-writing --amp-access --saved-policies --api-source 207db55d8c3797ad1df1
```

Replace the expected fingerprint for later API builds using the reviewed source. The recent writing check compares three dated links and thumbnail versions with the archive. The AMP access check sends one additional read to the fixed saved report with the staging Origin. It rejects redirects, missing or ambiguous origin headers, invalid JSON and unavailable projections. Passing these checks confirms a public response at check time. Verify browser rendering separately with the site's offline AMP suite. No live mail checks or new worker jobs are requested.

### Review the three API containers

Run the read-only monitor on Debian. Compare the public startup fingerprint, recorded Git revision and file check separately. The monitor reads the selected four files by checksum in each running public, broker and observer container. A missing or duplicate service, unreadable checksum, changed container or revision switch can prevent a comparison. Retry after a switch. Investigate any persistent mismatch before changing the deployment. This check covers the four files that the development agent updates, and leaves the private relay and database alone. A file match cannot establish process health or job delivery.

The saved detail check also verifies separate AMP fallback, unavailable and missing-data markup. The API check prints a status for each policy and transport projection. A timed negative observation counts as checked. An empty cache is reported as no result. Last-known observations require a date as well as a time. Never interpret a missing cache entry as proof of a missing DNS record.

### Archive and live result checks

On a workstation use the checksum-verified installer checkout. The following optional checks distinguish the deployed article navigation and result guidance from an older website build.

```bash
python3 verify_release.py --pooled --years --search --reports --result-states --saved-details --comparison --article-links
```

The optional search check compares Cloud results for Linux across both sizes, checks each filter reset, preserves an encoded ampersand and distinguishes zero matches from a page beyond the archive. It requests five fixed pages and their feeds.

The reports check verifies the TLSA, network path and reputation pages use the saved report, distinguish missing data and return from explicitly fictional examples to the right domain. The archive check compares publication years, article counts and numeric jump targets with the ordered show-all feed. The result check reads fixed staging HTML for the overview, all five live detail pages and the Service Map. It checks automatic follow-up URLs, missing-result guidance, navigation to saved observations and suppression of unavailable snapshots. It does not execute AMP or submit a lookup. To test browser behaviour separately, use the website's `tests/amp_browser.py` and `tests/amp_integration.py` with local captures and the matching API checkout.

### Container rollback evidence

The isolated GitHub Docker matrix checks a stalled worker, an unavailable broker, an unavailable private publisher and a website with an empty article feed. Each fixture passes its image smoke test first. The normal switch must then fail its health check, restore the original image IDs, remove the pending journal and pass health checks again. The website exercise also switches and restores its nginx container with PHP. Use the job logs to confirm the final recovery assertions. Check the installed revision and local health separately on each host. Never run these disposable Compose fixtures on a shared server.

### Offline live and saved navigation test

Run this optional check on a workstation as an unprivileged user. Use reviewed website and API checkouts, Playwright, a local Chromium executable and the captured AMP runtime files listed in the website's `tests/amp_browser.py`. Start in a clean fixture environment without database or worker settings. Set SITE_TESTS to the website tests directory, API_SRC to the API checkout root, CAPTURES to the capture directory and CHROMIUM to the browser executable.

The following fixed HTML downloads do not execute the pages or request any live checks. Capture the eleven pages together after confirming the deployed revision. Do not copy cookies, tokens or browser profiles.

```bash
(
  set -eu
  cd "$CAPTURES"
  base=https://new.dawnbringer.net/tools/
  curl -qfsS --max-time 15 --max-filesize 2000000 -o overview.html "$base"
  for key in mx spf dmarc mta_sts tls_rpt; do
    curl -qfsS --max-time 15 --max-filesize 2000000 -o "live-$key.html" "${base}?domain=dawnbringer.net&record=$key"
    curl -qfsS --max-time 15 --max-filesize 2000000 -o "saved-$key.html" "${base}services/?domain=dawnbringer.net&saved=$key"
  done
)
PYTHONPATH="$SITE_TESTS:$API_SRC" python3 roundtrip.py "$CAPTURES" --chromium "$CHROMIUM"
```

The test intercepts browser requests and runs the API, broker and worker with a temporary SQLite queue and synthetic DNS. It checks all five records twice at each width, first without stored details and then with a dated storage fixture. The second pass substitutes only the saved report sources. Verify four PASS lines, the expected source identifier, no additional jobs and no reporting address on the page. These runs cannot establish the state of the hosted PostgreSQL tables, the installed worker or the live broker connection.


### Feed recovery checks

Run `python3 verify_release.py --pooled --feed-retry --years --search` on a workstation after the feed retry release. Check the home page, the first two archive pages, show-all and a filtered search for a refresh button bound to the correct AMP list. The verifier compares each numeric article ID with its URL and checks that show-all has no numbered navigation. It does not induce errors on staging. Use the offline browser tests for repeated 503 responses and keyboard recovery.

For the tested API revision `67e111401dfc41c0c58bfb3e42f4716dace7e64daabefb06810057b960f5a6e6`, the expected public source ID is `f22685aae8bd6b37edb3`. Use the following workstation check for this revision with the feed recovery build or a compatible successor. Earlier examples using `207db55d8c3797ad1df1` apply to the previous API revision only.

```bash
python3 verify_release.py --pooled --feed-retry --details --result-states --saved-details --comparison --article-links --recent-writing --amp-access --saved-policies --search --years --reports --api-source f22685aae8bd6b37edb3
```

API revision `ffa4ebd6a26b6e6b2a83f68ff0978d02b69c49f9db7855135bb8eaaf2c8ea21b` has public source ID `d779b745e61754142a61`. The transport helper recognises this exact tested pair and the earlier reviewed pairs; it still rejects crossed, shortened or unknown revision/source combinations.

For host evidence, use the verified checkout and the full separately approved site and API revisions with the read-only monitor. Compare the worker to its own release. A successful public check does not confirm the broker, the worker image or a private review gateway. Retain the latest healthy images and their rollback records. At the original cutoff on 26 December 2026 at 02:56:57 Stockholm time, stop promotions. After the next polling cycle confirm temporary timers stopped and both daily image timers remain enabled. Do not restart development mode.

## API migration agent

The Debian API poll can consume one approved release ID from
`migrations/agent-request.txt` at the active API revision. The first release
is `history-v1` followed by a single LF. The request is in API staging commit
`baab4cc4484b267bfa3a148611df802134b4958cccd5a3d6660035df0388958b`.
The catalogue pins API staging `876dfefe7dc19aea32c7e56e45e2a8a7551155d9bfc066612e08cb166d93283a`.
The helper expects API source ID `8e6aeef16643da2b738e` and uses the same pinned
SQL. A verified previous receipt still prevents replay. A prior
`history-v1.attempt` remains a hold, including a failure of the previous
source check. Inspect the journal, database and backup state before recovery.
The automatic upgrade requires the exact agent from installer PR 35.
The agent verifies its digest and rejects subsequent changes to protected paths.
Both manual approval and automatic execution must fall before the earlier of
the host deadline and 26 December 2026 at 01:56:57 UTC.

This release applies history-v1 only. Daily confirmations require a separate
reviewed migration. Before enabling days, rehearse the history disable path
on a restored PostgreSQL 17 database. Confirm that publishing a report after
disable stores no new answer history. See [API PR 42](https://github.com/AngeliqueDawnbringer/dawnbringer-api/pull/42)
for fresh and existing installations.
Requests carry no commands, arguments, URLs, credentials or SQL.

The trusted host installer must first provision the updated poller using
`sudo /usr/bin/python3 -I site.py --enable-migrations` from the verified
installer release. This operation preserves the original deadline and timers.
Only the API host can enable it. The existing poller cannot install itself
from an application commit. Do not mount the admin socket or database
credentials in application containers.

Once provisioned, the next successful API poll consumes the request automatically.
The installed catalog fixes the exact helper commit, path and SHA-256.
The helper pins the SQL. Unrecognized releases require a reviewed catalog
update. An agent upgrade does not clear holds or replay completed migrations.
The agent checks the active revision, runtime diff, helper bytes, deadline,
patch status and deployment locks. The helper requires a healthy worker and
enough space for a private dump and a network-isolated restore. It tests
the forward migration, permissions, history fixture and disable path on
that restore before applying the transaction on the API database.
If needed, the transaction installs or upgrades the transport projection.
The history seed uses only observations that remain in PostgreSQL.
A failed postflight disables capture and retains cleanup and transport.
No live restore or destructive database reset is automated.

Check `--agent-status` and the API unit journal. A receipt at
`/opt/dawn-dev/history-v1.done` records successful activation, not ongoing
health. A remaining `history-v1.attempt` indicates an in-progress or held
operation. Inspect the database state, private backup and journal before
deciding whether recovery is necessary. A new request cannot reset a hold.
Retain the private dump under the existing backup policy.

## December server agent releases

The explicit --arm-window bootstrap enables the existing API timer to check
installer releases. It keeps the original server deadline and refuses a
deadline later than 2026-12-26 01:56:57 UTC. No timer is created.
Stopping development removes the local opt-in and migration approval.
An in-flight migration may finish its health checks or disable capture.
Live collection and retention do not depend on the installer timer.

For a successor, add the current site.py SHA-256 to refresh_predecessors.
Update site.py, the monitor digest, tests and SHA256SUMS. Set agent-release.json
to exactly three keys. Use the installed SHA-256 for "from", the new site.py
SHA-256 for "to", and the integer 1798250217 for "until". Preserve the guard.
Release through the installer owner's main push. The API timer checks the
GitHub workflow identity, original workflow bytes, repository, branch, actor,
run sequence, successful result, release pair and checksums before activation.
The installer repository and owner account are trusted for root code during
this opt-in window. Protect both. API staging cannot publish agent releases.
Do not skip an intermediate release until its activation has been confirmed.
Only an unchanged window can renew catalog approval. Holds remain in effect.

### Temporary mail worker agent updates

The Debian API deployment already includes the broker and observer.
Workers use mTLS to submit results to the broker. They have no observation
database, migration credentials or local history to upgrade. Normal application
updates remain independent of agent updates.

On a previously enrolled worker with an active development timer, the
verified site.py option `--arm-worker-window` opts the temporary agent into
the same reviewed installer releases. It backs up dev.py and preserves the
signed manager, worker source updater, certificates, maintenance and patch
timers. The existing worker poll checks releases following source updates.
The earlier of the original worker deadline and 2026-12-26 01:56:57 UTC
applies. There is no new development window. On expiry the ordinary worker
update path resumes. Never use the API migration command on a worker.

### Staging cache release for website PR 47

The existing opted-in Debian site poll can switch from the FPM baseline to
the pinned PR 47 worktree during the original window. It checks the complete
stack diff, reviewed config digest, running image and nginx syntax. Only
the cache container is recreated. The site lock excludes web patching.
The existing source poll accepts application changes against either reviewed
stack during the transition. No general infrastructure path is enabled.

Verify X-Dawn-Cache-Policy get-only-v1 on /, /blog/ and /api/articles/latest,
meaningful content and a subsequent cache HIT. Check --agent-status and
the next site poll. If the postflight fails the poll restores the previous
cache using the same image and leaves cache-v1.attempt for investigation.
If interrupted, compare website-revision and the running config mount with
the old and new worktrees under /opt/dawn-web before recovery. Preserve the
worktrees, attempt marker and logs. A successful release leaves cache-v1.done.
No database restore, new timer, window extension or worker changes are needed.

### History status before the queue rollout

On the managed API host, run the verified installer checkout's
`sudo /usr/bin/python3 -I monitor.py --history-status`. The command does
not install the poller, change timers, clear markers, migrate data or start
containers. It reads a fixed set of PostgreSQL 17 catalogue flags in a
read-only transaction. Credentials stay in the database container. Output
does not include customer records or raw command errors.

Exit 2 means missing, conflicting or incomplete evidence. Preserve any
attempt marker. A previous helper receipt needs review even when it prevents
replay. A missing daily migration is expected on history-v1 alone.
Exit 0 covers the reviewed agent, runtime, receipt ancestry, absence of the
listed holds and expected schema structure. It does not confirm recent
collection, backup quality, release eligibility or readiness to cut over.
Check the separately reported temporary window and follow API ADR-005
before switching the observer. Never extend the deadline to clear a hold.

## Broker build reporting

On the API host, use a verified checkout and run `sudo python3 -I monitor.py --broker-status`.
Add `--watch` for JSON lines every 15 seconds. The normal full monitor also prints this report.
The command reads Docker state locally. It installs nothing and sends nothing externally.

Compare `broker.source_id` with `source_id` at https://api.dawnbringer.net/v1/basic/amp/status.
The monitor hashes the same four files in the broker container independently.
Each container report gives its immutable image ID, start time, individual file hashes
and combined source ID. The separate standby ID covers standby.py, dawn_orders.py and
release.json in that order. A null result means no stable measurement. A receipt records
an earlier deployment step and cannot establish current health, routing or worker activity.
The recorded revision may advance without a change to the running image.
Single checks exit 2 if the core broker cannot be measured.

## Private Edge first installation (signed detection-only release)

Download the reviewed `install-edge.sh` and verify its SHA256 against the
reviewed installer release. The independently commissioned public signing key is already pinned in
the reviewed installer; no key argument or fingerprint prompt is needed:

```bash
sudo bash edge.sh
```

Save the downloaded `install-edge.sh` as `edge.sh` if desired. The shell checks
the exact pinned Edge public key, reuses an existing dedicated Edge registry
credential or the owner-authorized inline GHCR credential from the protected
root Docker configuration (no other credentials or settings), and asks for
one hidden read-only token only if neither exists. It pulls the exact immutable
signed carrier, verifies its release, rich evidence and private installer archive,
and derives approved local configuration inside that private installer.
No digest argument, commissioning descriptor, extra START prompt, private route
data, credential or signing key is supplied through the public installer.

Edge is a drop-in replacement. The installer does not inspect, stop or
reconfigure the incumbent or probe port occupancy. Docker uses the signed
`restart: unless-stopped` policy and owns binding/retry behavior; the operator
controls the incumbent separately. An installed/restarting gateway is not
evidence of operational health. Verify actual sites, TLS, broker mTLS and
protected routes once healthy. The single stable `dawn-edge` Docker gateway
uses the signed date-build tag. ACME stays dormant. If rollback is needed,
confirm the exact newly installed Edge container, stop it with
`sudo docker stop dawn-edge` and manually restore the incumbent. Preserve
images, volumes and private receipts. An existing Edge installation is not
overwritten by this initial installer.

See [standard production installer interface](docs/adr/standard-production-installer-interface.md).
