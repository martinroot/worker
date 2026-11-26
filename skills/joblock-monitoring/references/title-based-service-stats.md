# Daily review stats from project titles

Use when the owner asks how many reviews of which service arrived today, why an account is idle, or wants a per-service/per-account breakdown.

## Procedure

1. Read the day's cards from `market_projects` (`SELECT id,source,status,title,price WHERE DATE(created_at)=%s`) through `engine.db()`. Do not grep `engine.py` for credentials.
2. Build the rejection set from `status='black'` **and** the `"чёрный"` marker string in `portal/mll_filter.py`. Count rejected separately; do not silently drop them.
3. Derive the service from the **title**, not from `reviews.service`. The registry's `service` column is a different taxonomy and only covers imported jobs. A title can name several services — allow multiple tags and say explicitly that the per-service rows do not sum to the project count.
4. Treat «карты» as maps only in map context (`яндекс карт`, `google maps`, `2gis`, `на картах`). A bare `карт` also matches «Оформление дебетовой карты» and creates a false service.
5. In `reviews/data/registry.db` read the active accounts, `reviews` published on that day, and `assignments`. Report incoming projects and published reviews as **two different numbers**. With no assignment rows, there is no factual per-account attribution — report the available pool, its daily limits, and a clearly labelled even-distribution estimate only.
6. Call out a service whose account is dead while its incoming count is high: that is the money-blocking fact, not a statistic footnote.

## Pitfalls

- `meta` names like «отзывы» in a title are not a service; keep an explicit «другое» bucket.
- A header that says «Яндекс карты» belongs to both Яндекс and Карты; double counting is expected once disclosed.
- The published-review table can be empty for the day while the feed has hundreds of review requests — say «0 published» instead of implying the stats are broken.
- Report the arithmetic the owner can check: total projects, rejected, passed, then service rows.

Run `scripts/title_service_stats.py <YYYY-MM-DD>` from this skill to produce the JSON summary.
