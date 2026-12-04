# Reviews in which a store says it is owed money for reviews

Shopify removes reviews and their authors edit them, so the texts are kept here as captured (snapshot `{{ S["snapshot"] }}`).

- Phone numbers are replaced by tokens. The same number always gets the same token, so a number used under two store names can still be seen: {{ shared_numbers() }}.
- In one review the name of the person accused is replaced by `[NAME]`.
- That an app owner or a middleman made the deal is what the reviewer says. We have not checked it.

## From the caught stores: {{ S["said"]["network_reviews"] }} reviews, {{ S["said"]["network_stores"] }} stores

{{ confession_blocks(True) }}

## From stores outside them: {{ S["said"]["other_reviews"] }} reviews, {{ S["said"]["other_stores"] }} stores

These stores have too few reviews to be picked up by the two rules.

{{ confession_blocks(False) }}

## Read and not counted

Every review of one or two stars since {{ P["since"] }} that matches the payment phrases (`SAID_SO_PATTERN` in `scripts/analyze.py`) was read in full. These matched and were left out:

{{ not_counted_table() }}
