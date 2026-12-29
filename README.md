# Train Trumps - daily Instagram post generator

Generates one ready-to-post Instagram post per day (1080x1350 JPEGs + caption + hashtags + alt text) from your
train catalogue, and can optionally publish it through the Instagram Graph API.

| Post type | Config name | What it makes |
|---|---|---|
| Card of the Day | `card` | Your real card artwork on a branded background, plus a fun fact |
| Top 5 lists | `top_list` | 6-image carousel: a cover ("Top 5 fastest trains in Europe"), then one slide per train with its photo, name, flag, ranked stat and top speed. Auto-generated from every sort/filter combo: ranking x (Europe or one country) x engine type x era x "still in service". There are no "in the world" lists, because the catalogue doesn't cover the whole world |
| Record breakers | `record` | #1 of a ranking per country / engine type / era, with the margin over the runner-up |
| Anniversaries | `anniversary` | "This train turns 50 this year" (preferring 100/50/25/10 milestones) |
| Polls | `poll` | "Which would you rather ride?" - two random trains, vote A/B in comments |
| Higher or Lower | `higher_lower` | 2-slide carousel: question, then the reveal |

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/import_battle_of_trains.py   # build data_real/ from the Battle of Trains data (see below)
python -m trumps validate              # which post types does the data support?
python -m trumps preview               # one of each type -> output/preview/
python -m trumps schedule              # which post type is due on each of the next 14 days
python -m trumps run                   # today's post -> output/<date>/
python -m trumps run --date 2026-12-25 --type top_list   # backfill / force a type
python -m trumps run --force           # regenerate today's post
pytest                                 # tests
```

`run` is idempotent: running twice on the same day will not generate (or publish) a second post.

## Your data

The catalogue is `data_real/trains.csv` (path set in `config.yaml`). It is built from the Battle of Trains data repo
(`trains-v4.csv` plus the `cards v3` card images) by `scripts/import_battle_of_trains.py`:

```bash
python scripts/import_battle_of_trains.py                        # every country that has cards on disk
python scripts/import_battle_of_trains.py --countries CH AT      # only some countries
python scripts/import_battle_of_trains.py --src /path/to/battle-of-trains-data-main
```

It writes `data_real/trains.csv`, symlinks the card images into `data_real/images/cards/`, and copies the country flags
into `assets/flags/`. For each train's photo it uses the **original photo** if one is in `data_real/photos_original/`
(any sub-folders; matched by the file name in the CSV's `card_photo_file` column; use `--photos DIR...` for other
locations). Trains with no original photo fall back to the photo area cropped out of their card into
`data_real/images/trains/` (lower resolution, with the card's corner ribbon and badge trimmed off).

To add photos: unzip the release files `inputs-v1-photos-eu-part-*.zip` and `inputs-v1-photos-us.zip` into their own
sub-folders of `data_real/photos_original/` and rerun the import. The importer prints how many trains got an original photo
and how many fell back to a crop, and removes crops that are no longer needed.
Rerun it whenever the source data, cards or photos change.
The card symlinks point into the source folder, so keep it where it is (or rerun the import after moving it).

Want to try the generator without the real data? `python scripts/make_sample_data.py` creates a small dummy catalogue in
`data/`; point `paths.data` in `config.yaml` at `data/trains.csv` to use it. Delete `data/` again when you're done.

### Using your own CSV

Any CSV works. Required columns: `id`, `name`, `country`.
Everything else is optional; a train is simply skipped for any post that needs a field it lacks.

| Column | Example | Notes |
|---|---|---|
| `id` | `de-ice3` | unique, stable |
| `name` | `ICE 3 (BR 403)` | |
| `country` | `Germany` | exactly as you want it displayed; used for filtering and hashtags |
| `engine_type` | `electric` / `diesel` / `steam` | free text, lower-cased |
| `year` | `2000` | year built / introduced |
| `speed_kmh`, `power_kw`, `tractive_effort_kn`, `weight_t`, `length_m` | `330` | numbers only |
| `in_service` | `yes` / `no` | powers "still in service" lists |
| `card_set` | `Germany Set 1` | |
| `fun_fact` | `Set a steam record...` | **recommended** - overrides the auto-generated fact |
| `train_image`, `card_image` | `images/trains/de-ice3.jpg` | paths relative to the CSV. `train_image` is used on Top 5, record, poll and higher/lower posts |
| `country_code` | `DE` | optional ISO-2 code; selects the flag in `assets/flags/<code>.png` |

Run `python -m trumps validate` after every data change; it reports missing images and which post types are available.

Auto-generated fun facts are rough comparisons (football pitches, family cars, elephants). They are fine as a fallback,
but hand-written facts in `fun_fact` will always be better - even a few dozen for your best-known trains helps.

## Customising

`config.yaml` controls branding (name, colours, call-to-action), the round-robin rotation, regions, list sizes, anniversary
milestones, cooldowns (how long before a card/list/pair can repeat), eras, country wording and hashtags.
Drop `Bold.ttf` / `Regular.ttf` into `assets/fonts/` to use your brand font; otherwise system fonts are used.

To add a post type: write `trumps/posts/<name>.py` with `build(ctx) -> Optional[Post]` and register it in
`trumps/posts/__init__.py`. Layout primitives live in `trumps/draw.py`.

## The daily schedule

One post a day, in a round-robin cycle set in `config.yaml`:

```yaml
rotation:
  start: 2026-12-08        # this day gets the first entry; each following day the next one, wrapping round
  order: [card, anniversary, top_list, card, record, poll, higher_lower]
```

So the cycle is Card of the Day, Anniversary, Top 5, Card of the Day, Record breaker, Poll, Higher or Lower, then it
starts again. Change the order (or repeat a type) to change the mix. The plan depends only on the date, so rerunning a day
gives the same type. If the planned type can't be built from the data, the `fallback` list is tried in order.
`python -m trumps schedule --days 30` prints what is due when.

Lists are about a **region or a country**, never "the world": `regions` in `config.yaml` defines Europe (a list of
countries); the USA and every other country get their own lists.

## Running it daily

**On Cloudflare (Worker cron + container + R2)** - the recommended way; no server to look after. See the next section.

**cron on a machine of your own** - `0 7 * * * cd /path/to/project && .venv/bin/python -m trumps run --publish`
(the slides must be reachable at `PUBLIC_BASE_URL`, see "Publishing to Instagram").

**Your own server** - `deploy/setup_server.sh` sets up a fresh Ubuntu/Debian server: it downloads the data repo and its
releases with a read-only GitHub token, builds `data_real/`, creates a `.env` template, and can serve the slides over
HTTPS (`DOMAIN=...`) and install the daily cron job (`INSTALL_CRON=yes`). Read the comments at the top of the script
first.

## Running it on Cloudflare (Worker cron + container + R2)

How it works: a Cloudflare **Worker** with a cron trigger wakes up at 07:00 UTC (`wrangler.jsonc`) and starts a **container**
built from the `Dockerfile`. The container runs `python -m trumps.cloud_job`. It reads its memory (`history.json`,
today's state) from a **private** R2 bucket, builds the post - downloading only the few pictures that post uses -
uploads the slides to a **public** R2 bucket (Instagram downloads them from there) and publishes. It never posts twice
for one day, and it publishes only while `PUBLISH` is `"true"` in `wrangler.jsonc`.

Two buckets, on purpose: the pictures are licensed, so they live in a private bucket. A public R2 bucket is public as a
whole, so it holds nothing but the finished slides. `workers_dev` is off, so the Worker has no public address.

One-time setup:

1. **R2:** in the Cloudflare dashboard create two buckets, `trumps-data` (leave private) and `trumps-slides`. On
   `trumps-slides` open Settings > Public access and enable the **r2.dev** address; note it (`https://pub-....r2.dev`).
   It is meant for testing and can be throttled; connect a custom domain later if you want one. Then R2 > Manage API
   tokens > create a token with *Object Read & Write* for **both** buckets; note the Access Key ID, Secret Access Key
   and the account endpoint (`https://<account id>.r2.cloudflarestorage.com`).
2. **Your `.env`** (never committed): add `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and
   `PUBLIC_BASE_URL` (the r2.dev address of the slides bucket, no trailing `/`).
3. **Build the data and send it once:** `python scripts/import_battle_of_trains.py` (JPEG cards, no symlinks), then
   `pip install -r requirements-cloud.txt`, `python scripts/upload_data_to_r2.py --dry-run`, then the same without
   `--dry-run` (about 4 GB, 11,751 files; safe to re-run, it skips what is already there).
4. **Test the buckets:** `python -m trumps.cloud_job --check` (writes and deletes a test file, fetches a test image from
   the public address).
5. **Put `PUBLIC_BASE_URL` in `wrangler.jsonc`** (replace `https://pub-REPLACE-ME.r2.dev`).
6. **Deploy.** Either of these:
   - *Without Docker on your machine:* push this folder to a **private** GitHub repository (check `git status` first:
     `data_real/`, `output/`, `.env`, `.venv/` and `node_modules/` must not be listed), then in the Cloudflare dashboard
     go to Workers & Pages > Create > import a repository, and pick it. Name the Worker `train-trumps` (the `name` in
     `wrangler.jsonc`), leave the build command empty, deploy command `npx wrangler deploy`. Cloudflare builds the
     Docker image itself.
   - *With Docker running locally:* `npm install`, `npx wrangler login`, `npx wrangler deploy`.

   The first deploy can take several minutes before the container works.
7. **Add the secrets** (Worker > Settings > Variables and Secrets, type *Secret*, or `npx wrangler secret put NAME`):
   `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `IG_USER_ID`, `IG_ACCESS_TOKEN`.
8. **Rehearse (nothing is posted while `PUBLISH` is `"false"`):** set the cron in `wrangler.jsonc` to a time a few
   minutes ahead (for example `"30 14 * * *"` for 14:30 UTC), deploy, wait, and look in the `trumps-slides` bucket for
   `<date>/slide_N.jpg`. Check the Worker's logs (Observability) for "the daily job finished". Then put the cron back
   to `"0 7 * * *"`.
9. **Go live:** change `"PUBLISH": "false"` to `"true"` in `wrangler.jsonc` and deploy. Change it back to pause posting.
   (Edit the file, not the dashboard: the file wins on the next deploy.)

A secret changed in the dashboard reaches the container on its next start (the next run). Re-running a day is safe: a
published post is skipped, and a built-but-not-published post is reused. Cron triggers are not retried, so if a run
fails you see it in the Worker logs, fix the cause and run the day by hand (step 8's trick with a near-term cron).

## Publishing to Instagram (optional, untested against a live account)

The default is *generate and review*: you get the images and caption each day and post them yourself. Auto-publishing
(`python -m trumps run --publish`) is implemented in `trumps/publish.py`, tested against a simulated Graph API but
**not yet against a real Instagram account**, so try it on a throwaway account first.

### One-time setup
1. Switch the Instagram account to **Business or Creator** (Instagram app > Settings > Account type).
2. Create a **Facebook Page** from your personal Facebook account (it can be set to unpublished: nothing is ever posted
   there) and connect it to the Instagram account (Instagram app > Edit profile > Page). The API requires this link.
3. At developers.facebook.com create an app (type Business) and add the Instagram product. You need the permissions
   `instagram_basic`, `instagram_content_publish`, `pages_show_list` and `pages_read_engagement`. While you are the
   app's admin and the account is yours, no App Review is needed.
4. In the Graph API Explorer pick your app, tick those permissions and generate a (short-lived) user token.
5. Turn it into your account ID and a long-lived Page token, saved to `.env` (git-ignored, readable only by you):
   ```bash
   export IG_APP_ID=...  IG_APP_SECRET=...        # app dashboard > Settings > Basic
   python -m trumps ig-token                      # asks for the short-lived token (hidden); add --page "Name" if needed
   ```
6. Host your `output/` folder at a **public URL** (Instagram downloads the images itself) and add
   `PUBLIC_BASE_URL=https://.../` to `.env`, so that `PUBLIC_BASE_URL/<date>/slide_1.jpg` opens in a browser.
   Optionally add `IG_APP_ID` / `IG_APP_SECRET` to `.env` too, so `doctor` can show the token's expiry.

`.env` is read automatically; real environment variables (e.g. GitHub secrets) take precedence.

### Check, rehearse, go
```bash
python -m trumps doctor                  # account, token + permissions, daily quota, can Instagram fetch a slide? (posts nothing)
python -m trumps run --dry-run           # today's post: shows what would be sent and checks every image URL (sends nothing)
python -m trumps run --publish           # the real thing; never publishes the same day twice
```

The publisher retries temporary failures (network, 5xx, rate limits) but never the final publish call, so a lost reply
can't create a duplicate post. It sends each slide's alt text; if Instagram rejects that parameter it posts without it.

Limits worth knowing: only JPEG is accepted (the pipeline already saves JPEG); the API cannot add poll *stickers*
(the poll post asks for "A or B" in the comments instead); captions are capped at 2,200 characters and 30 hashtags
(enforced); Meta caps API posts per account per 24 hours (`doctor` shows your usage).

## Things to check before going live

- **Image rights**: make sure you may use the train photos and card artwork on social media.
- **Data accuracy**: lists and records are only as right as your CSV. The data has no weight or length, so "heaviest" and "longest" posts can't be made, and tractive effort is blank for many trains.
- The first week of output is worth reading by eye; titles are generated from your data and a quirky value can produce an odd post.

## Layout

```
config.yaml              branding, round-robin rotation, regions, thresholds
data_real/trains.csv     your catalogue (built by scripts/import_battle_of_trains.py)
data_real/photos_original/  the original train photos (unzipped release files)
assets/flags/            country flag images
scripts/                 import_battle_of_trains.py, upload_data_to_r2.py, make_sample_data.py
deploy/setup_server.sh   optional: set up a Linux server instead of Cloudflare
trumps/data.py           CSV loading + filtering
trumps/queries.py        ranking x filter -> every possible Top-N / record
trumps/posts/*.py        one module per post type
trumps/draw.py           Pillow primitives
trumps/flags.py          flag image lookup
trumps/pipeline.py       plan -> generate -> save
trumps/publish.py        Instagram Graph API client
trumps/cli.py            run / preview / validate / schedule / doctor / ig-token
trumps/cloud_job.py      the daily job run in the container (R2 state, slides upload, publish)
trumps/remote.py         R2 (and folder) storage, lazy picture download
wrangler.jsonc, src/index.js, Dockerfile   the Cloudflare Worker (cron) and the container it starts
requirements-cloud.txt   what the container installs
output/<date>/           slide_N.jpg, caption.txt, post.json
output/history.json      what has been posted
```
