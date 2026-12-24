# Private editorial review for staging

This is a manual, one-article session for a trusted reviewer with sudo on the managed Debian server. No DNS, host nginx, development timer or public container changes are required. The reviewer can edit a summary or restore a prior live version as a new edition. It cannot create articles, delete history, manage users, change images or approve workers. The existing worker review process stays separate.

## Reading draft notes

When a summary is missing, the assistant skips relative time references such as “today” and “last year” so an archived announcement does not read like current news. Check the original date before accepting any introduction. Existing summaries stay unchanged.

Link notes refer to numbered links in the stored HTML, including external links in the count. The check looks only for missing or duplicate targets within that source. The rendered page may add its own targets. Check the preview before editing. The assistant makes no link requests, includes no target values in notes and never repairs or publishes automatically.

When Dot suggests only a cover, an empty or whitespace-only summary makes
the entire review session read-only. You can compare editions and review
the proposed alternative text. Open a separate session without the proposal
to edit a summary or restore an edition. No artwork is uploaded.

## Start a session

Use a private SSH terminal. Confirm current staging backups and an isolated restore test before approving writes. A preview is read-only. Choose a quiet interval outside image replacement. A replaced publisher requires a fresh session.

Set REV to the full 64-character commit from a successful Dawn checks run with the private-review job. Review the files and compare the two digests below with that revision before running as root. The following example opens article 1113.

```bash
(
  set -eu
  umask 077
  test "${#REV}" = 64
  cd "$(mktemp -d)"
  base="https://raw.githubusercontent.com/AngeliqueDawnbringer/install-scripts/$REV"
  for f in editor.py drafts.py; do curl -qfsSLo "$f" "$base/$f"; done
  sha256sum --strict -c <<'HASH'
cd6735cadf829c600e9e06b7e1933201d028847c364e50fa33af370341e4c58c  editor.py
d3ca385e6222845ff8b1f480595a4eac78bec0e4ecd73caa444602b63cb9be61  drafts.py
HASH
  sudo /usr/bin/python3 -I editor.py 1113
)
```

The launcher builds a disposable review container and checks for one staging publisher with a private network and no port bindings. It uses that container's network namespace and mounts the publisher credential read-only. The credential never goes to the browser. The reviewer process runs unprivileged with a read-only filesystem. It exposes only a temporary Unix socket inside a private directory. The launcher checks for an unauthenticated 401 response before presenting a session password. Do not copy the password into chat, screenshots or shell commands.

1. Run the printed SSH forwarding command on your workstation in a second terminal. Substitute your normal SSH destination if necessary. Keep the workstation listener on 127.0.0.1. SSH must allow forwarding to a remote Unix socket.
2. Run `curl -qs -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18765/` on the workstation. Expect 401. Stop if it differs.
3. Open http://127.0.0.1:18765/ in a private browser window. Use editor and the password shown only in the first terminal. Confirm the article ID, current edition, original source and any proposed summary. A suggestion stays local until reviewed.
4. Preview the changes. For a summary, choose **Edit draft** to return to the text shown in the preview. Preview the revision again before approving. Rollback previews preserve the historical edition. Only the explicit approval button submits a write to the private publisher. A source change invalidates the approval. After a single approved write the reviewer reads back the current edition and compares the article, cover version and contents with the preview. If verification fails the write may already have succeeded. Check history and do not resubmit the same approval.
5. Open Edition history for up to five summaries per page with cover versions and dates. The history page lists which parts of each earlier edition differ from the current one. It compares with the current edition even on older pages. A cover difference needs separate review because an article rollback cannot restore previous image bytes. Unavailable editions cannot be selected. For rollback, select the earlier edition, preview every difference and explicitly approve a new edition. Withdrawn editions and conflicting cover revisions are blocked. Avoid concurrent media replacements. The publisher checks the article version atomically, while the separate media check runs immediately before submission.
6. Follow “Check published edition” to verify the approved text and edition number against staging. This link opens the exact edition without reapplying a Dot suggestion. A suggestion pinned to an earlier edition will still be refused at the original session URL. Close the private browser and tunnel. Press Enter in the first terminal to stop the disposable container. Authentication expires within an hour. Verify the printed container ID is absent with `sudo docker ps -a --filter id=CONTAINER_ID`. If the terminal was killed abruptly, inspect and stop only that session by its ID.

## Restricted hostname

Use `--private-origin` only with an existing private, access-controlled TLS gateway for https://publish.dawnbringer.net. The gateway must have access as the dedicated reviewer to this session's printed Unix socket. Preserve Host, Origin and the reviewer's Basic authorization header, disable caching and request body or credential logging, and restrict access to the reviewer before forwarding. Never point a public ingress at the socket or the publisher. The launcher does not provision this gateway, DNS or certificates.

Verify certificate validation and a 401 challenge from the authorized private client before signing in. Check that unauthenticated users outside the private boundary cannot reach the reviewer at all. If those controls are unavailable use the SSH procedure. This is a temporary editorial interface. Scheduling, persistent reviewer identity and worker approvals are separate work.

If publication is unconfirmed, follow the history link. It opens the edition from before the submission, including when a Dot proposal has become stale. Check the current edition and the next edition before taking any action. Never resubmit an uncertain write.

## Illustration review

The draft assistant checks image tags even when the article already has a summary. Each note identifies the image by its position in the source, counting img and amp-img from one. It lists up to four examples of each issue and a count for the rest. Review unsupported sources, missing dimensions and omitted alt attributes against the original article. A decorative image can intentionally have empty alternative text. Versioned publisher media can supply its own dimensions and fallback description.

These notes are hints for human review. The assistant makes no requests for images and cannot establish that the referenced bytes exist, that a caption is correct or that an illustration needs replacement. The editor still requires a separate explicit approval for a summary change or rollback. The suggestions cannot grant approval or change media.

## Browser checks before a review session

On a development workstation with Playwright for Python and a compatible Chromium executable, run `python3 editor_browser.py --chromium /path/to/chromium`. The test intercepts document loads, uses an in-memory publisher and aborts other browser requests. It covers both allowed origins at three widths. It exercises preview, returning to a draft, previewing again, approving a fixture edition, restoring a fixture and viewing an illustration-only suggestion. It does not test the actual gateway, authentication challenge, TLS or host isolation.

For a real session, verify the expected private access controls first. Preview a summary adjustment and return with **Edit draft**. Stop before approval when checking connectivity. If the editor returns 403, confirm the browser sends the exact session origin on POST and that the gateway preserves it. Keep the editor’s same-origin referrer policy and reject missing, null and unexpected origins. Never substitute a constant Origin at the gateway.


## Cover checks during human review

Preview checks the referenced media version before showing the approval button.
If the cover changes between preview and approval, the editor checks again
and stops before submitting the article. Review the current media and start a
fresh preview. A combined Dot suggestion can change only the summary in this
session. The cover idea and alternative text remain private. Restoring an
article edition does not replace image files. The checks are separate reads,
so avoid concurrent media writes during the final approval.
