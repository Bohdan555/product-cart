#!/usr/bin/env bash
# Повна перевірка «Кошика з акцій» перед словом «готово». Вердикт: МОЖНА ВИКЛАДАТИ / НЕ МОЖНА.
#   tools/qa/run_all.sh            — локально: тести + свіжий сервер з порожньою базою + усі сценарії (з реєстрацією)
#   tools/qa/run_all.sh <URL>      — живий сайт: лише безпечне для продакшну (гість, нічого не записуємо в базу)
# Звіти й знімки — у $QA_OUT (за замовч. тимчасова папка, шлях друкується наприкінці).
# Швидко (лише змінене): QA_ONLY="rating share" tools/qa/run_all.sh [URL] — pytest завжди, далі лише названі сценарії.
# Коли який рівень — docs/qa.md.
set -u
cd "$(dirname "$0")/../.."
URL=${1:-}
OUT=${QA_OUT:-$(mktemp -d /tmp/qa-XXXX)}
mkdir -p "$OUT"
declare -a RES=()
FAIL=0
ONLY=" ${QA_ONLY:-} "
run() {
  local name=$1; shift
  if [ -n "${QA_ONLY:-}" ] && [ "$name" != pytest ] && [[ "$ONLY" != *" $name "* ]]; then return; fi
  printf '… %-12s' "$name"
  local t0=$(date +%s)
  if "$@" >"$OUT/$name.log" 2>&1; then RES+=("✓ $name"); echo "✓ ($(( $(date +%s) - t0 )) с)"
  else RES+=("✗ $name — $OUT/$name.log"); FAIL=1; echo "✗"; grep -E "^✗|^!|ERR|Error|FAILED|ПІДСУМОК|ПРОБЛЕМ" "$OUT/$name.log" | head -20 | sed 's/^/    /'; fi
}
if [ -z "$URL" ]; then
  run pytest .venv/bin/python -m pytest -q
  DB=$(mktemp -d)/qa.db
  DB_PATH=$DB APP_SECRET=qa-secret-0123456789abcdef .venv/bin/uvicorn api.index:app --port 8799 >"$OUT/server.log" 2>&1 &
  SRV=$!; trap 'kill $SRV 2>/dev/null' EXIT
  for _ in $(seq 40); do curl -s -o /dev/null http://127.0.0.1:8799/healthz && break; sleep 0.5; done
  URL=http://127.0.0.1:8799
  run smoke      node tools/qa/smoke.js "$URL" "$OUT/smoke" --login
  run journeys   node tools/qa/journeys.js "$URL"
  run back_nav   node tools/qa/back_nav.js "$URL"
  run swipe      node tools/qa/swipe.js "$URL" "$OUT"
  run cart       node tools/qa/cart_clear.js "$URL"
  run cookmode   node tools/qa/cookmode.js "$URL"
  run voice      node tools/qa/voice_cmds.js "$URL"
  run profile    node tools/qa/profile.js "$URL"
  run morph      node tools/qa/morph.js "$URL"
  run sheets     node tools/qa/sheets.js "$URL"
  run bigtext    node tools/qa/bigtext.js "$URL"
  run imgskel    node tools/qa/img_skeleton.js "$URL"
  run favorites  node tools/qa/favorites.js "$URL"
  run share      node tools/qa/share.js "$URL"
  run deckcard   node tools/qa/deckcard.js "$URL"
  run silpo_go   node tools/qa/silpo_go.js "$URL"
  run inapp      node tools/qa/inapp.js "$URL"
  run rating     node tools/qa/rating.js "$URL"
  run family     node tools/qa/family.js "$URL"
  run layout     node tools/qa/layout.js "$URL" "$OUT/layout"
  grep -E '"lvl": "(ERROR|CRITICAL)"|Traceback' "$OUT/server.log" | head -5 > "$OUT/server-errors.log"
  if [ -s "$OUT/server-errors.log" ]; then RES+=("✗ помилки сервера — $OUT/server-errors.log"); FAIL=1; fi
else
  run smoke      node tools/qa/smoke.js "$URL" "$OUT/smoke"
  run journeys   node tools/qa/journeys.js "$URL"
  run layout     node tools/qa/layout.js "$URL" "$OUT/layout"
  run cookmode   node tools/qa/cookmode.js "$URL"
  run imgskel    node tools/qa/img_skeleton.js "$URL"
  run favorites  node tools/qa/favorites.js "$URL"
  run deckcard   node tools/qa/deckcard.js "$URL"
fi
echo; printf '%s\n' "${RES[@]}"
echo "Звіти й знімки: $OUT"
if [ $FAIL = 0 ]; then echo "ВЕРДИКТ: МОЖНА ВИКЛАДАТИ"; else echo "ВЕРДИКТ: НЕ МОЖНА — є провали вище"; fi
exit $FAIL
