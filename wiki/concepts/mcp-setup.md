---
tags: [mcp, configuration, tools, cli]
category: concept
---

# Model Context Protocol (MCP) Setup

This document describes how Model Context Protocol (MCP) servers are configured, managed, and cached in the Antigravity environment.

## 1. Workspace Configuration

MCP servers can be configured locally for a specific repository so that they are discovered automatically by workspace-based editors:

*   **Claude Code**: Looks for `.mcp.json` at the workspace root.
*   **Pi**: Looks for `.pi/mcp.json`.
*   **Antigravity CLI**: Loads `.agents/plugins/context7/mcp_config.json` (plus global `~/.gemini/config/mcp_config.json` for `qmd`).

### Format (.mcp.json / .pi/mcp.json)
```json
{
  "mcpServers": {
    "qmd": {
      "type": "stdio",
      "command": "bash",
      "args": ["-lc", "export NVM_DIR=\"$HOME/.nvm\"; . \"$NVM_DIR/nvm.sh\" >/dev/null 2>&1; nvm use 24 >/dev/null 2>&1; exec qmd mcp"]
    },
    "context7": {
      "type": "stdio",
      "command": "bash",
      "args": ["-lc", "export NVM_DIR=\"$HOME/.nvm\"; . \"$NVM_DIR/nvm.sh\" >/dev/null 2>&1; nvm use 24 >/dev/null 2>&1; exec npx -y @upstash/context7-mcp@4.9.3"]
    }
  }
}
```

Workspace-defined servers configured in this way are active when the agent is running inside that specific repository.

## 2. Global Configuration

Global MCP servers are available across all workspaces and sessions. They are configured in `mcp_config.json` files within the system configuration directories.

* **Paths**:
  - `~/.gemini/antigravity-cli/mcp_config.json` (Primary configuration path for CLI)
  - `~/.gemini/config/mcp_config.json` (Shared configuration directory)
* **Format**:
  Matches the standard JSON structure used in workspace configuration.
  ```json
  {
    "mcpServers": {}
  }
  ```

If a server is configured globally, it will load automatically on CLI startup regardless of the current workspace.

## 3. MCP Plugins

In the Antigravity/Gemini CLI (`agy`), local MCP servers are registered as workspace-level plugins via the plugin manager.

* **Install local plugin**:
  ```bash
  agy plugin install ./packages/mcp-knowledge-rag
  ```
  *(Reads the `plugin.json` and `mcp_config.json` files inside the package directory and registers the server. Since it uses relative execution paths, it only executes when `agy` is launched from the project root).*

* **Uninstall plugin**:
  ```bash
  agy plugin uninstall knowledge-rag
  ```

* **Plugin Command Reference**:
  - `agy plugin list`: List all imported and active plugins.
  - `agy plugin install <target>`: Install a new plugin from a marketplace or local package.
  - `agy plugin uninstall <name>`: Uninstall a plugin.
  - `agy plugin enable <name>`: Enable a disabled plugin.
  - `agy plugin disable <name>`: Disable a plugin.

Plugins store their files under `~/.gemini/antigravity-cli/plugins/`. Uninstalling a plugin via the CLI removes it from active plugins but might leave the physical folder structure. If necessary, you can clean it up manually with:
```bash
rm -rf ~/.gemini/antigravity-cli/plugins/<pluginName>
```

## 4. Cached Tool Schemas

To improve performance and support lazy loading, the CLI caches tool schemas and metadata for active servers.

* **Path**: `~/.gemini/antigravity-cli/mcp/<serverName>`

If an MCP server or plugin is uninstalled or removed from `mcp_config.json`, the CLI may still display it if cached schemas are present. In these cases, clean up the cache by deleting the folder:
```bash
rm -rf ~/.gemini/antigravity-cli/mcp/<serverName>
```

## 5. Adding Remote / Third-Party MCP Servers

To install a third-party or remote MCP server locally in this workspace, follow the standard plugin pattern:

1. **Create a local package directory**:
   ```bash
   mkdir -p packages/mcp-<server-name>
   ```

2. **Add a `plugin.json`**:
   Create `packages/mcp-<server-name>/plugin.json` containing:
   ```json
   {
     "name": "<server-name>",
     "version": "1.0.0",
     "description": "MCP server plugin wrapper"
   }
   ```

3. **Add a `mcp_config.json`**:
   Create `packages/mcp-<server-name>/mcp_config.json` containing:
   * **Option A (Hosted SSE/Browser login)**:
     ```json
     {
       "mcpServers": {
         "<server-name>": {
           "type": "stdio",
           "command": "npx",
           "args": ["-y", "mcp-remote@latest", "https://mcp.example.com/mcp"]
         }
       }
     }
     ```
   * **Option B (Personal API Key)**:
     ```json
     {
       "mcpServers": {
         "<server-name>": {
           "type": "stdio",
           "command": "npx",
           "args": ["-y", "@example/mcp-server"],
           "env": {
             "API_TOKEN": "<YOUR_PERSONAL_API_KEY>"
           }
         }
       }
     }
     ```

4. **Install the plugin**:
   Run the plugin installation command in the CLI:
   ```bash
   agy plugin install ./packages/mcp-<server-name>
   ```

5. **Verify active status**:
   ```bash
   agy plugin list
   ```
