#!/usr/bin/env bash
# Giao một thẻ việc cho coding agent ngoài Claude Code, trong worktree riêng.
#
#   bash scripts/dispatch.sh <kiro|copilot|codex|agy> <MÃ> [file-phan-hoi-review]
#   Ví dụ: bash scripts/dispatch.sh kiro C1b
#
# Chạy được trong Git Bash trên Windows (lệnh Bash của Claude Code chạy bằng Git Bash).
# Mỗi CLI phải đã đăng nhập sẵn một lần ở chế độ tương tác.
set -uo pipefail

AGENT="${1:?Thiếu tên agent: kiro|copilot|codex|agy}"
TASK="${2:?Thiếu mã thẻ, ví dụ C1b}"
FEEDBACK="${3:-}"

ROOT="$(git rev-parse --show-toplevel)" || exit 1
CARD="$ROOT/tasks/$TASK.md"
[ -f "$CARD" ] || { echo "Không thấy $CARD"; exit 1; }

BRANCH="feat/$TASK-$AGENT"
WT="$ROOT/.claude/worktrees/$AGENT-$TASK"
LOGDIR="$ROOT/.agent-logs"
mkdir -p "$LOGDIR"
LOG="$LOGDIR/$AGENT-$TASK-$(date +%Y%m%d-%H%M%S).log"

# Lần đầu: tạo worktree từ HEAD hiện tại của main. Vòng sửa: dùng lại worktree cũ.
if [ ! -d "$WT" ]; then
  if git -C "$ROOT" show-ref --verify --quiet "refs/heads/$BRANCH"; then
    git -C "$ROOT" worktree add "$WT" "$BRANCH" >/dev/null || exit 1
  else
    git -C "$ROOT" worktree add -b "$BRANCH" "$WT" HEAD >/dev/null || exit 1
  fi
fi
BASE="$(git -C "$ROOT" merge-base main "$BRANCH")"

# Agent ngoài không được thấy khóa Anthropic hay AWS.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN TK_ANTHROPIC_API_KEY \
      AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE

# Chỉ dẫn ghi ra file (đã gitignore) để tránh lỗi mã hóa tiếng Việt khi truyền qua dòng lệnh Windows.
PROMPT_FILE="$WT/.agent-prompt.md"
{
  echo "# Giao việc $TASK"
  echo
  echo "Bạn đang làm thẻ việc $TASK của dự án Thật Không?."
  echo "Đọc AGENTS.md, docs/09-agent-workflow.md và tasks/$TASK.md, rồi làm đúng phạm vi của thẻ."
  echo "Test chạy offline (LLM_PROVIDER=fake; DynamoDB và S3 dùng moto)."
  echo "Khi xong: chạy lệnh kiểm thử trong thẻ; ghi tasks/$TASK.report.md theo mẫu trong docs/09; git add -A; commit theo Conventional Commits, có ($TASK) ở cuối."
  echo "Không push, không đổi nhánh, không deploy, không sửa file ngoài mục \"Được sửa\"."
  echo
  echo "## Ghi file"
  echo "Mọi file là UTF-8 không BOM, xuống dòng LF (.editorconfig). Ghi file bằng công cụ sửa file của bạn, hoặc bằng Python: open(p, \"w\", encoding=\"utf-8\", newline=\"\\n\")."
  echo "Không dùng Set-Content, Out-File, echo ... > hay here-string của PowerShell để ghi file: chúng đã làm hỏng tiếng Việt (thành ? hoặc Ã...) và thêm BOM ở các thẻ trước."
  echo "Trước khi commit, kiểm mọi file đã sửa: không bắt đầu bằng EF BB BF, giải mã được bằng UTF-8, không có chữ Việt bị thay bằng ? hay Ã, áº, Ä‘."
  if [ -n "$FEEDBACK" ]; then
    echo
    echo "## Vòng sửa theo review"
    echo "Chỉ sửa các điểm dưới đây, chạy lại test, rồi commit \"fix: address review ($TASK)\"."
    echo
    cat "$FEEDBACK"
  fi
} > "$PROMPT_FILE"

INSTRUCTION="Read the file .agent-prompt.md in the current directory and follow it exactly. Do not commit .agent-prompt.md."

# Giới hạn thời gian nếu có lệnh timeout của coreutils (Git Bash có sẵn).
TO=""
if timeout --version >/dev/null 2>&1; then TO="timeout ${AGENT_TIMEOUT:-45m}"; fi

# Kiro Enterprise: đăng nhập bằng tổ chức (kiro-cli login), không cần KIRO_API_KEY.
# Mặc định dùng Auto (hệ số credit 1.0x). Muốn ghim mô hình: KIRO_MODEL=<id> bash scripts/dispatch.sh kiro T05
KIRO_ARGS=()
if [ "$AGENT" = "kiro" ]; then
  if ! kiro-cli whoami >/dev/null 2>&1; then
    echo "Kiro CLI chưa đăng nhập. Chạy 'kiro-cli login' một lần ở terminal, chọn Use with Your Organization."
    exit 3
  fi
  [ -n "${KIRO_MODEL:-}" ] && KIRO_ARGS+=(--model "$KIRO_MODEL")
fi

cd "$WT" || exit 1
case "$AGENT" in
  # Kiro CLI 2.0+: chế độ headless dùng phiên đăng nhập đã lưu.
  kiro)    $TO kiro-cli chat --no-interactive --trust-all-tools ${KIRO_ARGS[@]+"${KIRO_ARGS[@]}"} "$INSTRUCTION" ;;
  # GitHub Copilot CLI: chế độ lập trình cần --allow-all-tools.
  copilot) $TO copilot -p "$INSTRUCTION" --allow-all-tools ;;
  # Codex CLI: kiểm tra lại cờ bằng `codex exec --help` nếu phiên bản của bạn khác.
  codex)   $TO codex exec --full-auto "$INSTRUCTION" ;;
  # Antigravity CLI: thử tay trước; trên Windows `agy -p` có báo cáo bị treo khi không có TTY.
  agy)     $TO agy -p "$INSTRUCTION" --dangerously-skip-permissions ;;
  *) echo "Agent không hỗ trợ: $AGENT"; exit 2 ;;
esac >"$LOG" 2>&1
STATUS=$?

COMMITS="$(git rev-list --count "$BASE"..HEAD)"
DIRTY="$(git status --porcelain | wc -l | tr -d ' ')"
echo "XONG agent=$AGENT task=$TASK exit=$STATUS commits=$COMMITS uncommitted=$DIRTY"
echo "branch=$BRANCH worktree=$WT log=$LOG"
if [ -f "tasks/$TASK.report.md" ]; then
  echo "report=$WT/tasks/$TASK.report.md"
else
  echo "CẢNH BÁO: agent chưa ghi báo cáo tasks/$TASK.report.md"
fi
[ "$STATUS" -eq 124 ] && echo "CẢNH BÁO: hết thời gian ${AGENT_TIMEOUT:-45m}"
exit "$STATUS"
