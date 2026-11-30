import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

const noFileInput = {
  selector: "JSXAttribute[name.name='type'][value.value='file']",
  message: "AGENTS rule 7: no file input in the buyer flow — use getUserMedia + canvas.",
};

export default tseslint.config(
  { ignores: ["dist", "public/mockServiceWorker.js"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { globals: globals.browser },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-hooks/set-state-in-effect": "off",
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
      "no-restricted-globals": ["error", { name: "fetch", message: "Call the API through src/api/client.ts." }],
    },
  },
  { files: ["src/api/client.ts", "src/**/*.test.{ts,tsx}", "e2e/**"], rules: { "no-restricted-globals": "off" } },
  {
    files: ["src/features/buyer/**", "src/camera/**", "src/features/common/**"],
    rules: { "no-restricted-syntax": ["error", noFileInput] },
  },
);
