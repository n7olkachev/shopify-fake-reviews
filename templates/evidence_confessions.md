# Reviews stating promised payment for reviews went unpaid

Shopify removes reviews and their authors edit them, so the texts are kept here as captured (snapshot `{{ S["snapshot"] }}`). All {{ S["said"]["total_reviews"] }} reviews ({{ S["said"]["total_stores"] }} stores) explicitly state payment was promised for completed review work and went unpaid.

- **Store-identity caveat:** Store names shown below (including names resembling real brands such as `Richemont`) are unverified display names from public Shopify review cards, not verified businesses. Note also that `Thrift store @ United States` is a shared display key holding at least two distinct Shopify accounts in this snapshot.
- Phone numbers are replaced by numbered tokens where present ({{ S["said"]["numbered_phone_reviews"] }} of the {{ S["said"]["total_reviews"] }} reviews, {{ S["said"]["distinct_phone_tokens"] }} distinct numbers; {{ S["said"]["no_phone_reviews"] }} contain no phone number). The same number always gets the same token so reuse across stores stays visible: {{ shared_numbers() }}.
- Names of individuals accused in reviews are replaced by `[NAME]`.
- That an app owner or a middleman made the deal is solely the reviewer's claim (and 1-star reviews can also reflect retaliation when a developer declines a solicitation). We have not verified any claim against private records.

## From the caught stores: {{ S["said"]["network_reviews"] }} reviews, {{ S["said"]["network_stores"] }} stores

{{ confession_blocks(True) }}

## From stores outside them: {{ S["said"]["other_reviews"] }} reviews, {{ S["said"]["other_stores"] }} stores

These stores did not clear the Tier 1 thresholds: some have only one or two reviewed developers, while others reviewed three developers of Network 1 just below the Rule 2 score cutoff (for example `Voydwear` scored `5.57` against the `6.0` cutoff).

{{ confession_blocks(False) }}

## Read and not counted

Every review of one or two stars since {{ P["since"] }} that matches the payment phrases (`SAID_SO_PATTERN` in `scripts/analyze.py`) was read in full. These matched and were left out:

{{ not_counted_table() }}
