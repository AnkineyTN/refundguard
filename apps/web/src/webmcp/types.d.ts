// Minimal types for WebMCP (docs/17-ui-webmcp.md section 1); lib.dom does not have them yet.
// The entry point is `document.modelContext`, not `navigator.modelContext`.

interface WebMcpAnnotations {
  /** The tool only reads. */
  readOnlyHint?: boolean;
  /** The tool changes data. */
  consequentialHint?: boolean;
  /** The result holds text a buyer wrote. */
  untrustedContentHint?: boolean;
}

interface WebMcpTool {
  name: string;
  description: string;
  inputSchema: Record<string, unknown>;
  annotations?: WebMcpAnnotations;
  /** Returns a string (JSON text). `ctx` may be missing in a browser that passes none. */
  execute(input: unknown, ctx?: { signal?: AbortSignal }): Promise<string>;
}

interface WebMcpModelContext {
  /** There is no unregisterTool: pass a `signal` and call `abort()` to remove the tool. */
  registerTool(tool: WebMcpTool, options?: { signal?: AbortSignal }): Promise<unknown> | void;
}

interface Document {
  readonly modelContext?: WebMcpModelContext;
}
