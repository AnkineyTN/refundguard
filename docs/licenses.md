# Thư viện mã nguồn mở và giấy phép

Cập nhật: 02/12/2026 (C7a). README mục 12 trỏ tới file này.

**Phạm vi:** chỉ các thư viện khai báo **trực tiếp** (`dependencies` và `devDependencies` của `apps/web` và `contracts`; `dependencies` và nhóm dev của `services/ai`, `services/api`, `services/mcp`). Thư viện gián tiếp (phụ thuộc của các thư viện này) không liệt kê; danh sách đầy đủ nằm trong `pnpm-lock.yaml` và các file `uv.lock`.

**Nguồn giấy phép:** metadata đã cài trên máy, không đoán.

- Node: trường `license` trong `node_modules/<gói>/package.json` (qua thư mục `node_modules` của `apps/web` và `contracts`).
- Python: `importlib.metadata` trong môi trường uv của từng gói (trường `License-Expression`, hoặc `License` khi gói chưa dùng trường kia).
- Gói `bedrock-agentcore` thuộc nhóm tùy chọn `agentcore`, không cài mặc định; đã cài bằng `uv sync --group agentcore` để đọc metadata.

**Chưa rõ:** không có gói trực tiếp nào. Cột "Phiên bản" là bản đã cài trên máy, có thể khác bản `package.json` hay `pyproject.toml` cho phép (`^`, `>=`). Mọi giấy phép bên dưới là giấy phép mã nguồn mở cho phép dùng, sửa và phân phối lại.

Công cụ chạy ngoài repo, không đóng gói vào sản phẩm và không nằm trong bảng: AWS SAM CLI, Docker, `cfn-lint` và `pytest`/`pyyaml` chạy qua `uvx` cho `infra/tests`.

## Web (`apps/web`)

### Chạy trong sản phẩm (`dependencies`)

| Gói | Phiên bản | Giấy phép |
|---|---|---|
| `@tanstack/react-query` | 5.108.4 | MIT |
| `ajv` | 8.20.0 | MIT |
| `ajv-formats` | 3.0.1 | MIT |
| `class-variance-authority` | 0.7.1 | Apache-2.0 |
| `clsx` | 2.1.1 | MIT |
| `idb-keyval` | 6.3.0 | Apache-2.0 |
| `lucide-react` | 1.83.0 | ISC |
| `msw` | 3.0.8 | MIT |
| `qrcode` | 1.5.4 | MIT |
| `react` | 19.3.1 | MIT |
| `react-dom` | 19.3.1 | MIT |
| `react-router` | 8.5.3 | MIT |
| `tailwind-merge` | 3.7.1 | MIT |

`msw` cũng cấp file `apps/web/public/mockServiceWorker.js` (cùng giấy phép MIT), dùng cho chế độ mock.

### Phát triển và test (`devDependencies`)

| Gói | Phiên bản | Giấy phép |
|---|---|---|
| `@eslint/js` | 10.0.1 | MIT |
| `@playwright/test` | 1.65.1 | Apache-2.0 |
| `@tailwindcss/vite` | 4.3.5 | MIT |
| `@testing-library/dom` | 10.4.2 | MIT |
| `@testing-library/jest-dom` | 8.0.0 | MIT |
| `@testing-library/react` | 16.3.3 | MIT |
| `@testing-library/user-event` | 14.6.13 | MIT |
| `@types/node` | 22.20.7 | MIT |
| `@types/qrcode` | 1.5.6 | MIT |
| `@types/react` | 19.3.3 | MIT |
| `@types/react-dom` | 19.3.0 | MIT |
| `@vitejs/plugin-react` | 6.3.0 | MIT |
| `eslint` | 10.16.0 | MIT |
| `eslint-plugin-react-hooks` | 7.1.1 | MIT |
| `fake-indexeddb` | 6.2.8 | Apache-2.0 |
| `globals` | 17.14.0 | MIT |
| `jsdom` | 31.0.1 | MIT |
| `tailwindcss` | 4.3.5 | MIT |
| `typescript` | 5.9.3 | Apache-2.0 |
| `typescript-eslint` | 8.74.0 | MIT |
| `vite` | 8.4.0 | MIT |
| `vitest` | 5.1.2 | MIT |

## Hợp đồng (`contracts`, chỉ `devDependencies`)

| Gói | Phiên bản | Giấy phép |
|---|---|---|
| `@types/node` | 22.20.7 | MIT |
| `ajv` | 8.20.0 | MIT |
| `ajv-formats` | 3.0.1 | MIT |
| `json-schema-to-typescript` | 16.0.0 | MIT |
| `tsx` | 4.23.15 | MIT |
| `typescript` | 7.0.2 | Apache-2.0 |
| `vitest` | 5.1.2 | MIT |

## `services/ai`

| Gói | Nhóm | Phiên bản | Giấy phép |
|---|---|---|---|
| `anthropic` | chạy | 1.17.0 | MIT |
| `pydantic` | chạy | 2.14.4 | MIT |
| `pillow` | chạy | 13.0.0 | MIT-CMU |
| `boto3` | chạy | 1.44.13 | Apache-2.0 |
| `bedrock-agentcore` | chỉ cho image AgentCore (`agentcore`) | 1.28.0 | Apache-2.0 |
| `pytest` | dev | 9.2.0 | MIT |
| `ruff` | dev | 0.17.6 | MIT |
| `mypy` | dev | 2.4.1 | MIT |
| `datamodel-code-generator` | dev | 0.104.0 | MIT |
| `jsonschema` | dev | 4.26.0 | MIT |
| `moto` | dev | 5.2.6 | Apache-2.0 |
| `boto3-stubs` | dev | 1.44.13 | MIT |

## `services/api`

| Gói | Nhóm | Phiên bản | Giấy phép |
|---|---|---|---|
| `pydantic` | chạy | 2.14.4 | MIT |
| `boto3` | chạy | 1.44.13 | Apache-2.0 |
| `pytest` | dev | 9.2.0 | MIT |
| `ruff` | dev | 0.17.6 | MIT |
| `mypy` | dev | 2.4.1 | MIT |
| `moto` | dev | 5.2.6 | Apache-2.0 |
| `boto3-stubs` | dev | 1.44.13 | MIT |
| `jsonschema` | dev | 4.26.0 | MIT |
| `pyyaml` | dev | 6.0.4 | MIT |

## `services/mcp`

| Gói | Nhóm | Phiên bản | Giấy phép |
|---|---|---|---|
| `httpx` | chạy | 0.29.0 | BSD-3-Clause |
| `mcp` | chạy | 1.30.0 | MIT |
| `jsonschema` | dev | 4.26.0 | MIT |
| `mypy` | dev | 2.4.1 | MIT |
| `pytest` | dev | 9.2.0 | MIT |
| `pytest-asyncio` | dev | 1.5.0 | Apache-2.0 |
| `ruff` | dev | 0.17.6 | MIT |
