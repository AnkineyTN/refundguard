# <MÃ> · <Tên việc>

- **Agent:** sonnet-dev | kiro | copilot | codex | người
- **Làn:** AI | API | Hạ tầng | Web
- **Phụ thuộc:** <mã việc phải merge trước>
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

1–3 câu: việc này đóng góp gì cho mốc nào trong `docs/plan.md` mục 6.

## Đọc trước

- `docs/plan.md` mục 3.4, 3.4.1 và việc A2 ở mục 7 (ví dụ)
- `docs/contracts/llm.md`

## Được sửa (chỉ những đường dẫn này)

- `services/ai/app/challenge/**`
- `services/ai/tests/challenge/**`

## Giao diện phải tuân theo

Endpoint, hàm hoặc component; trỏ về đúng mục trong `docs/contracts/` và schema trong `contracts/`.

## Tiêu chí nghiệm thu

Chép từ `docs/plan.md` mục 7, tách thành các ý kiểm được bằng test:

- [ ] ...
- [ ] ...

## Lệnh kiểm thử

```bash
cd services/ai && LLM_PROVIDER=fake uv run pytest tests/challenge -q && uv run ruff check . && uv run mypy app
```

## Cấm

- Gọi Anthropic hay AWS thật trong test.
- Sửa `contracts/` hoặc `docs/` (trừ khi mục "Được sửa" ghi rõ).
