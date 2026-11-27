# Editing own Kwork cards (`/edit?id=<id>`)

Verified against the live seller form while repurposing own cards into automatable services.

## Actual URLs and controls

- Seller dashboard: `/manage_kworks`. The edit link is NOT under `/manage_kworks/edit`;
  the real target is `https://kwork.ru/edit?id=<id>`.
- On the dashboard, edit links are spans with `data-edit-kwork-id` and `data-href`,
  not anchors — read `data-href` from the DOM.
- Root rubric is the first `<select>` with no `name` (values: `15` Design, `11` Dev/IT,
  `5` Texts, `17` SEO, `45` Social, `7` Audio/video, `83` Business).
- Subrubric is `select[name=category_id]`. Set root first, dispatch `change`, wait
  ~1.5 s for the subrubric list, then set the category. Type is a radio group
  `input[type=radio][name^=attribute]`; labels live in the radio's parent `innerText`.
- After selecting the type, wait again before filling required attributes: dependent
  groups (CMS, counters, frameworks, DB type) are created asynchronously and are
  absent if you fill them too early.
- Save is `.js-save-kwork` (a DIV, not a button). Click it with Playwright, then
  re-load `/edit?id=<id>` and read fields back — a closed form is not proof.

## Fields that are not ordinary inputs

- Title: `.js-kwork-title-editor` (contenteditable). The `textarea[name=title]` is
  hidden; filling it does nothing visible.
- Description and buyer instructions: two `.trumbowyg-editor` divs. Use
  `locator.fill()` on the divs; the underlying textareas are synced by the editor.
  Do not fill the hidden `textarea` directly.
- Volume and package short descriptions are also contenteditable divs inside
  `.js-step-bundle`. Depending on the saved variant, either the single-package
  block or the three-package block is visible. Setting `textContent` plus
  `input`/`change`/`keyup`/`blur` events and syncing the hidden `textarea` works
  for both variants; do not rely on `locator.fill()` when the block is hidden.
- Prices are `<select>` choices whose values are backend values (e.g. `500` →
  displayed `400 ₽`). Relevant names: `typicalPriceSelect[...]`,
  `bundle_free_price_value[priceStandard|priceMedium|pricePremium]`,
  `min_volume_price`, `work_time`, `bundle_*_duration`.
- The title validator rejects parentheses and applies a Russian-language ratio.
  Keep titles in Russian with only letters, digits, colon, comma, dot, hyphen, `+`,
  `%`, `#` and apostrophe; put model names in the description, not the title.
- The volume field is integer-only and formats digits with a space (`10000` →
  `10 000`). It also enforces a minimum text length, so a single digit is rejected:
  use a numeric value with enough digits, not a short word that gets stripped to digits.
- Required hidden radio/checkbox attributes are styled: clicking the input does not
  update the Vue model. Click the sibling `label[for=<input id>]` and dispatch
  `change`/`input` on the input, otherwise DOM `checked` is set but validation still
  reports the field empty.

## Category-specific blockers

- Some subrubrics (observed: SEO audit) require a demo report PDF. After the first
  save, visible errors include «Загрузите демо-отчет». Upload a PDF through
  `input[type=file][accept=".pdf"]` and click `.js-save-kwork` again.
- Keep the PDF text ASCII if it is generated with reportlab/Helvetica; Cyrillic
  needs an embedded font.
- Do not retitle banned services (review parsers with personal data, marketplace
  scrapers for Ozon/Avito/WB) into equivalent wording — Kwork rejects them by
  meaning, not by exact string.
- Many Design, Audio/video, Texts and Dev/IT subrubrics refuse to save with
  «Необходимо загрузить не менее 5 примеров работ» until the account has at least
  five portfolio works. Add the portfolio works first; no amount of form filling
  bypasses this account-level requirement. Cover images must be ≥30 KB — generate
  textured/noisy images rather than flat-color PNGs, which compress below the limit.

## Safe batch recipe

1. Stop all parser/detail/chat workers and confirm no `bun parser.ts` process.
2. Build a JSON payload with id, root, cat, type value, title, plain-text
   description/instruction, volume, price, days.
3. Dry-run one card (`DRY=1`), read back every field, then save one card and
   verify by reload before running the batch.
4. Append one JSONL result per card with readback, post-click errors and the
   after-reload title/category. Report pass/fail counts, not just process exit.
5. Use `START`/`LIMIT` to retry only the failed tail after fixing a validator;
   do not re-run the whole batch.
