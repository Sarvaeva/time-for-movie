# Time for Movie — audience history

The separate **Update audience statistics** workflow collects the current Telegram channel member count using the existing bot and channel secrets (no posts are sent).

- Scheduled daily at 04:15 UTC (09:15 in Tashkent); also available via Actions → Update audience statistics → Run workflow on main. Scheduled jobs may start later than the configured time.
- Each successful run appends a dated row to audience.csv, preserving previous data. A rerun of the same GitHub run does not duplicate a saved snapshot.
- `subscriber_change` is the net change since the previous snapshot, blank for the first measurement; it is not necessarily a daily change if collected manually.
- `verified_published_posts` is the cumulative verified publication count from data/stats.json as of `publication_stats_updated_at`, not a live count of Telegram posts.
- Per-post views, reactions, and comments are blank until separate data collection is implemented; blank is not zero.
- Failed API requests never create fake data or expose the bot token. The CSV header is initially empty of observations; the first successful workflow run supplies the first real measurement.
