# The data

- **Snapshot:** `{{ S["snapshot"] }}` (UTC, in `SNAPSHOT`).
- **Source:** public app listings and review pages of `https://apps.shopify.com/`. How they were collected: [`METHODOLOGY.md` §1](../METHODOLOGY.md#1-the-data).
- **Size:** {{ n(M["rows"]["reviews"]) }} reviews and {{ n(M["rows"]["apps"]) }} apps.
- **Format:** UTF-8 CSV with a header row, fields quoted with `"` where needed and `""` for a quote inside a field. One zip per file, {{ zip_total }} in all, the largest {{ zip_largest }}. Times are in UTC.

Check the files before using them:

```bash
shasum -a 256 -c SHA256SUMS.txt      # sha256sum -c on Linux
```

## Files

{{ data_files_table() }}

`SHA256SUMS.txt` lists the SHA-256 of each file above. Reviews are split by the year of `reviewed_on` and sorted by `id`; apps are sorted by `handle`.

## `apps.csv`

| Column | Type | Meaning |
| --- | --- | --- |
| `handle` | text | The app's address: `https://apps.shopify.com/<handle>` |
| `name` | text | App name as listed |
| `developer_name` | text | Developer name as listed |
| `developer_handle` | text | The developer's slug on the listing page. Empty for most removed apps |
| `developer_country` | text | Country shown for the developer, if any |
| `launched_on` | date | Launch date shown on the listing. Empty for {{ n(C["listed_apps_without_launch_date"]) }} listed apps and for nearly all removed ones |
| `rating`, `rating_count` | number | Rating and number of ratings shown when the listing was last read |
| `built_for_shopify` | boolean | Whether the listing carried the Built for Shopify badge when last read |
| `categories` | JSON text | The listing's categories, as a list of `{"name": ..., "slug": ...}` |
| `listing_status` | number | 200 = listed; 404 = the page is gone; 410 = the page says the app is no longer available |
| `first_seen_at` | time | When the crawler first met the app |
| `listing_fetched_at` | time | When the listing was last read |
| `delisted_at` | time | When the crawler found the app removed, if it has |
| `reviews_synced_at` | time | When the app's review pages were last read to the end of a crawl |

Left out because nothing here uses them: support email, developer address and website, description, pricing and the other listing texts.

## `reviews_YYYY.csv`

| Column | Type | Meaning |
| --- | --- | --- |
| `id` | number | Shopify's review id: `https://apps.shopify.com/reviews/<id>` |
| `app_handle` | text | The app reviewed (`apps.handle`) |
| `rating` | number | 1 to 5 |
| `reviewed_on` | date | The date shown on the review. For an edited review Shopify shows the date of the edit |
| `edited` | boolean | Whether Shopify marks the review as edited |
| `body` | text | The review text; empty for star-only reviews. Masked as described below |
| `store_name` | text | The store's name as shown. Masked as described below |
| `country` | text | The store's country as shown, if any |
| `usage_text` | text | Time since install as shown, for example `4 days using the app` |
| `usage_hours` | number | The same in hours, as parsed by the crawler |
| `first_seen_at` | time | When the crawler first captured the review |
| `last_seen_at` | time | When the crawler last saw the review on Shopify |
| `deleted_at` | time | When the crawler requested a review it already held and got HTTP 404. Empty means "not seen removed", which is not the same as "checked at the snapshot time" |

Each row is the review as last seen. An edit made after `last_seen_at` is not in the data, and a removal is known only once the review has been requested again. When an app leaves the store (`listing_status` other than 200 in `apps.csv`) its reviews go with it, but their `deleted_at` stays empty. The reviews by the caught stores were all requested again shortly before the snapshot ([`METHODOLOGY.md` §7.6](../METHODOLOGY.md#76-what-has-been-removed)); most other reviews were not. The first removal was recorded on {{ C["first_removal_seen"][:10] }}.

Left out: developers' replies to reviews.

## What was masked

`scripts/export_dataset.py` builds these files from the crawler's tables and is the full record of what was changed. `MASKING.json` holds the counts for this snapshot.

| What | Where | Becomes | Count |
| --- | --- | --- | ---: |
| Phone numbers in the reviews where a store says it is owed money for reviews | `body` of {{ M["confession_reviews"] }} reviews | `[PHONE-02: +92 302 •••••••]`: a number per distinct phone, with the country and network prefix kept | {{ M["confession_phone_tokens"] }} numbers |
| The name of a person accused in a review | `body` of {{ M["reviews_with_a_name_masked"] }} reviews | `[NAME]` | {{ M["reviews_with_a_name_masked"] }} |
| Email addresses | `body` | `[EMAIL]` | {{ n(M["emails"]) }} in {{ n(M["review_texts_with_email"]) }} reviews |
| Phone numbers | `body` | `[PHONE]` | {{ n(M["phones"]) }} in {{ n(M["review_texts_with_phone"]) }} reviews |
| Email addresses and phone numbers | `store_name` | `[STORE-EMAIL-n]`, `[STORE-PHONE-n]` | {{ M["store_names"] }} store names |
| Email addresses and phone numbers | `developer_name`, `name` in `apps.csv` | `[DEV-EMAIL-n]` and the like | {{ M["developer_names"] }} developer names, {{ M["app_names"] }} app names |

- The numbered tokens keep things apart that were apart: the same phone number in two confession reviews gets the same token, and two store names that differed still differ.
- Masking goes by pattern (`scripts/masking.py`) and is best effort (plus targeted rules in `scripts/export_dataset.py` for {{ M["reviews_with_a_name_masked"] }} accused names, three uncued bare phone/digit strings in reviews, and three store names carrying uncued mobile or bank-account details). It looks for email addresses and for what is written like a phone number: an international number starting with `+`, the usual grouped formats, or a run of 9 to 15 digits right after a word such as "WhatsApp" or "contact". Order numbers, tracking codes and business registration numbers are left alone.
- Not masked: postal addresses and registration numbers that some merchants put in their store name, names of support staff and other people in review texts, and links.
- No field used to pick the stores is affected. Caught stores with a masked name: {{ masked_network_stores }}.
