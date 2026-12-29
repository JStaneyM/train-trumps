#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu/Debian server for the daily Train Trumps post.
#
# DO NOT RUN THIS until the owner of the data repo (JStaneyM) has agreed that the card and train
# pictures may be used for public posts and copied to your server.
#
# What it does (each step is skipped if it was already done, so it is safe to run again):
#   1. installs system packages (python3, unzip, git, GitHub CLI) and checks free disk space
#   2. downloads the data repo (tables, flags) and its two releases (cards-v3, inputs-v1) with a
#      READ-ONLY GitHub token, checks the inputs-v1 checksums, and unzips everything into its own folders
#   3. creates the Python environment and builds data_real/ with scripts/import_battle_of_trains.py
#   4. creates a .env template (you fill in the Instagram values yourself)
#   5. optional: serves only the finished slide images over HTTPS with Caddy   (set DOMAIN=...)
#   6. optional: installs the daily cron job                                  (set INSTALL_CRON=yes)
#
# Before you run it, copy the project to the server. It must live somewhere Caddy can read, for example:
#   sudo mkdir -p /opt/trumps && sudo chown "$USER" /opt/trumps
#   rsync -av --exclude .venv --exclude data_real --exclude output --exclude .env --exclude __pycache__ \
#         ./ you@your-server:/opt/trumps/
#
# Then, on the server:
#   cd /opt/trumps
#   bash deploy/setup_server.sh                      # asks for the GitHub token (typing is hidden)
#   DOMAIN=posts.example.com bash deploy/setup_server.sh      # also sets up HTTPS for the images
#   INSTALL_CRON=yes bash deploy/setup_server.sh              # also turns on the daily post (see warning)
#
# The GitHub token: create a fine-grained personal access token with access to ONLY the data repo and
# the single permission "Contents: Read-only". It is read from GH_TOKEN or typed at the prompt, is never
# written to disk, and can be deleted on github.com as soon as the download has finished.
#
# Settings you can override with environment variables:
#   DATA_REPO=JStaneyM/battle-of-trains-data   DATA_DIR=$HOME/trumps-data   KEEP_DOWNLOADS=no
#   DOMAIN=            (empty = no web server)  INSTALL_CRON=no   CRON_SCHEDULE="0 7 * * *"

set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_REPO="${DATA_REPO:-JStaneyM/battle-of-trains-data}"
DATA_DIR="${DATA_DIR:-$HOME/trumps-data}"
DOMAIN="${DOMAIN:-}"
INSTALL_CRON="${INSTALL_CRON:-no}"
CRON_SCHEDULE="${CRON_SCHEDULE:-0 7 * * *}"
KEEP_DOWNLOADS="${KEEP_DOWNLOADS:-no}"
EXPECTED_CARDS=5875
MIN_FREE_GB=20   # peak while setting up: unzipped cards 8 GB + photos 4 GB + JPEG cards 2.5 GB, minus zips as they are unzipped

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

[ -f "$APP_DIR/config.yaml" ] && [ -d "$APP_DIR/trumps" ] || die "run this from the copied project (config.yaml and trumps/ not found in $APP_DIR)"
[ "$(id -u)" -ne 0 ] || die "run as a normal user, not root (it uses sudo only where needed)"
command -v sudo >/dev/null || die "sudo is needed to install packages"

# ---------------------------------------------------------------- 1. packages and disk space
say "Installing system packages"
sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-venv python3-pip unzip git curl ca-certificates

if ! command -v gh >/dev/null; then
  say "Installing the GitHub CLI"
  sudo mkdir -p -m 755 /etc/apt/keyrings
  curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg >/dev/null
  sudo chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
    | sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null
  sudo apt-get update -qq
  sudo apt-get install -y -qq gh
fi

mkdir -p "$DATA_DIR"
free_gb=$(df -Pk "$DATA_DIR" | awk 'NR==2 {print int($4/1024/1024)}')
if [ "$free_gb" -lt "$MIN_FREE_GB" ]; then
  die "only ${free_gb} GB free on the disk holding $DATA_DIR; about ${MIN_FREE_GB} GB are needed while setting up"
fi

# ---------------------------------------------------------------- 2. download the data
if [ -z "${GH_TOKEN:-}" ]; then
  read -rsp "Read-only GitHub token for $DATA_REPO (hidden): " GH_TOKEN; echo
fi
export GH_TOKEN
gh api "repos/$DATA_REPO" --jq .full_name >/dev/null 2>&1 \
  || die "the token cannot read $DATA_REPO (check the token, its repository access and its 'Contents: Read' permission)"

SRC="$DATA_DIR/battle-of-trains-data"
if [ ! -d "$SRC/.git" ]; then
  say "Cloning the data repo (tables and flags; the pictures are release files)"
  auth="Authorization: Basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 | tr -d '\n')"
  # The header goes in through the environment, so the token is not in .git/config or in `ps`.
  GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraheader GIT_CONFIG_VALUE_0="$auth" \
    git clone --depth 1 "https://github.com/$DATA_REPO.git" "$SRC"
fi
[ -f "$SRC/data/trains-v4.csv" ] || die "data/trains-v4.csv is missing from the cloned repo"

CARDS="$DATA_DIR/cards"
mkdir -p "$CARDS"
if [ ! -f "$DATA_DIR/.cards-v3-done" ]; then
  say "Downloading release cards-v3 (about 8.7 GB, 5 to 20 minutes)"
  mkdir -p "$DATA_DIR/dl-cards"
  gh release download cards-v3 -R "$DATA_REPO" -D "$DATA_DIR/dl-cards" --pattern '*.zip' --skip-existing
  for z in "$DATA_DIR"/dl-cards/*.zip; do
    [ -s "$z" ] || continue
    say "Unzipping $(basename "$z")"
    unzip -oq "$z" -d "$CARDS"
    : > "$z"                                   # keep the name (so it is not downloaded again), free the space
  done
  touch "$DATA_DIR/.cards-v3-done"
fi

INPUTS="$DATA_DIR/dl-inputs"
if [ ! -f "$DATA_DIR/.inputs-v1-done" ]; then
  say "Downloading release inputs-v1 (photos and the 18 current cards, about 2 GB)"
  mkdir -p "$INPUTS"
  gh release download inputs-v1 -R "$DATA_REPO" -D "$INPUTS" --skip-existing \
    -p 'inputs-v1-photos-*.zip' -p 'inputs-v1-cards-patch3.zip' -p 'inputs-v1-SHA256SUMS.txt'

  say "Checking checksums"
  (cd "$INPUTS" && sha256sum --check --ignore-missing inputs-v1-SHA256SUMS.txt)

  say "Unzipping the 18 current cards over the old ones"
  unzip -oq "$INPUTS/inputs-v1-cards-patch3.zip" -d "$CARDS"

  for z in "$INPUTS"/inputs-v1-photos-*.zip; do
    name="$(basename "$z" .zip)"
    say "Unzipping $name"
    unzip -oq "$z" -d "$APP_DIR/data_real/photos_original/$name"
  done
  touch "$DATA_DIR/.inputs-v1-done"
fi

n_cards=$(find "$CARDS" -name 'image_*.png' | wc -l | tr -d ' ')
echo "Cards found: $n_cards (expected $EXPECTED_CARDS)"
[ "$n_cards" -eq "$EXPECTED_CARDS" ] || echo "WARNING: the card count differs; check the unzipped folders in $CARDS before posting"

# ---------------------------------------------------------------- 3. python environment and data_real
say "Creating the Python environment"
cd "$APP_DIR"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

say "Building data_real (4 to 5 minutes)"
.venv/bin/python scripts/import_battle_of_trains.py --src "$SRC" --cards "$CARDS" --out "$APP_DIR/data_real"

say "Checking that every post type can be built"
.venv/bin/python -m trumps validate
.venv/bin/python -m trumps schedule --days 7

if [ "$KEEP_DOWNLOADS" != "yes" ]; then
  say "Removing the downloaded zip files (the unzipped cards and photos stay)"
  rm -rf "$DATA_DIR/dl-cards" "$INPUTS"
fi

# ---------------------------------------------------------------- 4. .env template
if [ ! -f "$APP_DIR/.env" ]; then
  say "Creating a .env template"
  (
    umask 077                                  # inside a subshell, so it does not affect the later steps
    cat > "$APP_DIR/.env" <<'EOF'
# Instagram publishing settings. Never commit or share this file.
IG_USER_ID=
IG_ACCESS_TOKEN=
PUBLIC_BASE_URL=
# IG_APP_ID and IG_APP_SECRET are only needed for 'python -m trumps doctor' (token expiry); leave them off the server if you can.
EOF
  )
fi
chmod 600 "$APP_DIR/.env"

# ---------------------------------------------------------------- 5. optional: serve the slides over HTTPS
if [ -n "$DOMAIN" ]; then
  case "$APP_DIR" in /home/*|/root/*) die "put the project outside /home (for example /opt/trumps) so the web server can read output/" ;; esac
  say "Installing Caddy and serving only the slide images for $DOMAIN"
  if ! command -v caddy >/dev/null; then
    sudo apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https gpg
    curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
    sudo apt-get update -qq
    sudo apt-get install -y -qq caddy
  fi
  mkdir -p "$APP_DIR/output"
  # Only /<date>/slide_N.jpg is public. history.json, post.json and caption.txt answer with 404.
  sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
$DOMAIN {
	root * $APP_DIR/output
	@slides path_regexp ^/[0-9]+-[0-9]+-[0-9]+/slide_[0-9]+\.jpg\$
	handle @slides {
		file_server
	}
	handle {
		respond 404
	}
}
EOF
  sudo systemctl reload caddy || sudo systemctl restart caddy
  .venv/bin/python - "$DOMAIN" <<'EOF'
import sys
from trumps.config import update_dotenv
update_dotenv({"PUBLIC_BASE_URL": f"https://{sys.argv[1]}"})
EOF
  echo "PUBLIC_BASE_URL is now https://$DOMAIN . The domain's DNS A record must point to this server, and ports 80 and 443 must be open."
fi

# ---------------------------------------------------------------- 6. optional: the daily job
cron_line="$CRON_SCHEDULE cd $APP_DIR && .venv/bin/python -m trumps run --publish >> $APP_DIR/run.log 2>&1"
if [ "$INSTALL_CRON" = "yes" ]; then
  say "Installing the daily cron job (this posts to Instagram every day)"
  ( crontab -l 2>/dev/null | grep -vF "trumps run --publish" || true; echo "$cron_line" ) | crontab -
  echo "Installed: $cron_line"
  echo "The server clock decides when it runs. Check it with: timedatectl"
else
  say "The daily job is NOT installed yet. When you are ready, run this script again with INSTALL_CRON=yes, or add this line with 'crontab -e':"
  echo "$cron_line"
fi

say "Done. Next steps"
cat <<EOF
  1. Put IG_USER_ID, IG_ACCESS_TOKEN and PUBLIC_BASE_URL in $APP_DIR/.env (copy it with scp from your laptop, then delete any IG_APP_SECRET line).
  2. $APP_DIR/.venv/bin/python -m trumps doctor
  3. $APP_DIR/.venv/bin/python -m trumps run --dry-run
  4. Check the images in $APP_DIR/output/<date>/ by eye, then publish one post by hand:  .venv/bin/python -m trumps run --publish
  5. Only after that, turn on the daily job (INSTALL_CRON=yes).
  6. Delete the GitHub token on github.com now that the download is finished.
  7. The daily job only needs $APP_DIR (about 5 GB: JPEG cards, photos, tables). Once everything works you can
     free about 10 GB with:  rm -rf $DATA_DIR   (you would then have to download the releases again to rebuild data_real).
EOF
