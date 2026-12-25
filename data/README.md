# Time for Movie — editorial statistics

`stats.json` is a generated report; `publication_events.json` preserves evidence from GitHub Actions, keyed by run ID and attempt. The initial entries were verified against the repository's publication runs and logs on 2026-12-25. Running **Update editorial statistics** never calls Telegram or publishes a post.

The workflow refreshes the report after a completed **Publish to Telegram** run on `main`, or manually via Actions → Update editorial statistics → Run workflow. It uses the repository's built-in GitHub token, with read access to Actions and write access to repository contents. No new credentials are needed. The existing Telegram workflow and `post.txt` trigger are unchanged.

- Prepared versions: distinct nonempty committed `post.txt` contents, excluding tests, not the number of distinct films.
- Published posts: Telegram message IDs confirmed by publication logs, excluding tests. New public links are included if the Telegram response contains a channel username.
- Errors: failed/timed-out/startup-failed publication workflow attempts, including historic failed tests or setup failures.
- Test posts: the historic integration test or future post commits whose subject starts with `[test]`.
- Unverified successful runs: completed success without an explicit Telegram message ID; never counted as confirmed editorial publications.
- AI draft count, revision requests, and rejections remain `null` until the generation/review process provides actual records. GitHub cannot infer those events from `post.txt`.

The workflow keeps existing event evidence even if old Actions logs expire. It records historical attempts, including reruns, without reposting anything. It does not measure current Telegram channel contents, views, or deleted messages.
